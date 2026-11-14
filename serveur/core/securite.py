"""Sécurité : comptes, mots de passe hachés, rôles et jetons de connexion.

Principes :
- Les mots de passe ne sont JAMAIS stockés en clair (hachage bcrypt).
- La connexion délivre un jeton signé (JWT), valable une durée limitée,
  qui porte un identifiant unique « jti ». Chaque jti a UNE ligne dans la
  table `sessions` : le serveur peut donc RÉVOQUER un jeton (déconnexion,
  changement de mot de passe, désactivation) et juger l'INACTIVITÉ lui-même.
- Quatre rôles, chacun avec des préréglages de modules et de permissions ;
  une liste explicite (modules_explicites / permissions_explicites = 1)
  remplace le préréglage pour TOUS les rôles, pharmacien compris.
- Une seule permission d'administration : « gerer_acces » (comptes, modules,
  permissions, activation, réinitialisation des mots de passe).
"""
from __future__ import annotations

import secrets
import sqlite3
import time
from collections import defaultdict

import bcrypt
import jwt

from . import config
from .base_donnees import transaction

ROLES: tuple[str, ...] = ("pharmacien", "vendeur", "caissier", "assistant")
LONGUEUR_MIN_MOT_DE_PASSE = 8

# --- Modules et niveaux d'accès ----------------------------------------------
# Chaque compte a une liste de modules (écrans) : si modules_explicites = 0,
# le préréglage du rôle s'applique ; si = 1, la liste explicite s'applique
# (une liste explicite vide = aucun module, même pour un pharmacien).
MODULES_DISPONIBLES: tuple[str, ...] = (
    "tableau",      # tableau de bord + alertes
    "stock",        # consultation du stock
    "entrees",      # entrées en stock (réception)
    "inventaire",   # inventaire (comptage)
    "produits",     # catalogue (ajouter/modifier/supprimer)
    "fournisseurs", # fiches fournisseurs
    "commandes",    # commandes fournisseurs + suggestion de fin de journée
    "ventes",       # historique des ventes et factures
    "comptes",      # gestion des comptes (mon mot de passe inclus)
    "journal",      # journal d'audit
    "caisse",       # encaissement
    "chat",         # assistant IA
)
MODULES_PAR_ROLE: dict[str, tuple[str, ...]] = {
    "pharmacien": MODULES_DISPONIBLES,
    "vendeur": ("tableau", "stock", "caisse", "chat", "comptes"),
    "caissier": ("stock", "caisse", "comptes"),
    "assistant": ("tableau", "stock", "caisse", "chat", "comptes"),
}

# --- Opérations (permissions par logique métier) -------------------------------
# Les modules contrôlent les MENUS ; les permissions contrôlent les OPÉRATIONS
# sensibles (écritures). Comme pour les modules : permissions_explicites = 0
# applique le préréglage du rôle, = 1 applique la liste (vide = aucune opération).
# La gestion des comptes est regroupée sous UNE seule permission : « gerer_acces ».
PERMISSIONS_DISPONIBLES: tuple[str, ...] = (
    "ajouter_produit", "modifier_produit", "supprimer_produit",
    "entree_stock", "inventaire",
    "annuler_vente",
    "gerer_acces",
    "ajouter_fournisseur", "modifier_fournisseur", "supprimer_fournisseur",
    "creer_commande", "envoyer_commande", "recevoir_commande",
    "gerer_produits_controles",   # vente et registre des stupéfiants
    "voir_prix_achat",            # lecture des coûts (achat, marge, valeur du stock)
)
PERMISSIONS_PAR_ROLE: dict[str, tuple[str, ...]] = {
    "pharmacien": PERMISSIONS_DISPONIBLES,
    "vendeur": (),
    "caissier": (),
    # L'assistant (assistant pharmacien) part de zéro : dispenser les
    # stupéfiants est une case à cocher, pas un droit de naissance.
    "assistant": (),
}
# Règle réglementaire (inspirée d'officine-erp) : un caissier ne reçoit JAMAIS
# une permission liée aux stupéfiants.
PERMISSIONS_INTERDITES_CAISSIER: tuple[str, ...] = ("gerer_produits_controles",)


def _valider_permissions(permissions: list[str]) -> list[str]:
    """Vérifie une liste de permissions et la renvoie normalisée (sans doublons)."""
    inconnues = [p for p in permissions if p not in PERMISSIONS_DISPONIBLES]
    if inconnues:
        raise ValueError(f"Permission(s) inconnue(s) : {', '.join(sorted(set(inconnues)))}.")
    return list(dict.fromkeys(permissions))


def _valider_modules(modules: list[str]) -> list[str]:
    """Vérifie une liste de modules et la renvoie normalisée (sans doublons)."""
    inconnus = [m for m in modules if m not in MODULES_DISPONIBLES]
    if inconnus:
        raise ValueError(f"Module(s) inconnu(s) : {', '.join(sorted(set(inconnus)))}.")
    return list(dict.fromkeys(modules))


class ErreurAuthentification(Exception):
    """Connexion refusée : identifiants inconnus ou jeton invalide/expiré."""


class ErreurAutorisation(Exception):
    """L'utilisateur existe mais n'a pas le rôle requis pour l'action."""


class NomUtilisateurDejaPris(ValueError):
    """Le nom d'utilisateur est déjà utilisé (permet à l'API de répondre 409)."""


# --- Hachage des mots de passe -------------------------------------------

def hacher_mot_de_passe(mot_de_passe: str) -> str:
    """Transforme le mot de passe en empreinte illisible à sens unique (bcrypt)."""
    return bcrypt.hashpw(
        mot_de_passe.encode("utf-8"),
        bcrypt.gensalt(rounds=config.COUT_BCRYPT),
    ).decode("utf-8")


def verifier_mot_de_passe(mot_de_passe: str, mot_de_passe_hash: str) -> bool:
    """Vérifie qu'un mot de passe correspond à l'empreinte stockée."""
    return bcrypt.checkpw(mot_de_passe.encode("utf-8"), mot_de_passe_hash.encode("utf-8"))


# --- Validation -----------------------------------------------------------

def valider_nom_utilisateur(nom_utilisateur: str) -> str:
    """Normalise le nom (minuscules, sans espaces inutiles) et le vérifie."""
    nom = nom_utilisateur.strip().lower()
    if not nom:
        raise ValueError("Le nom d'utilisateur est obligatoire.")
    if len(nom) > 64:
        raise ValueError("Le nom d'utilisateur est trop long (64 caractères maximum).")
    return nom


def valider_mot_de_passe(mot_de_passe: str) -> None:
    if len(mot_de_passe) < LONGUEUR_MIN_MOT_DE_PASSE:
        raise ValueError(
            f"Le mot de passe doit contenir au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères."
        )


def valider_role(role: str) -> str:
    if role not in ROLES:
        raise ValueError(f"Rôle inconnu : {role}. Rôles possibles : {', '.join(ROLES)}.")
    return role


# --- Comptes --------------------------------------------------------------

def creer_utilisateur(
    conn: sqlite3.Connection,
    nom_utilisateur: str,
    mot_de_passe: str,
    role: str,
    *,
    peut_encaisser: bool = True,
) -> int:
    """Crée un compte et renvoie son identifiant."""
    nom = valider_nom_utilisateur(nom_utilisateur)
    valider_mot_de_passe(mot_de_passe)
    valider_role(role)
    hache = hacher_mot_de_passe(mot_de_passe)
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role, peut_encaisser)"
                " VALUES (?, ?, ?, ?)",
                (nom, hache, role, 1 if peut_encaisser else 0),
            )
        return curseur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise NomUtilisateurDejaPris("Ce nom d'utilisateur existe déjà.") from exc


def authentifier(
    conn: sqlite3.Connection,
    nom_utilisateur: str,
    mot_de_passe: str,
) -> dict:
    """Vérifie les identifiants et renvoie {id, nom_utilisateur, role}.

    Le message est volontairement le même quand le compte n'existe pas et quand
    le mot de passe est faux : on ne révèle pas si un nom d'utilisateur existe.
    """
    nom = nom_utilisateur.strip().lower()
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE nom_utilisateur = ?", (nom,)
    ).fetchone()
    # Même message pour compte inconnu, mot de passe faux OU compte désactivé :
    # on ne révèle jamais l'existence ni l'état d'un compte.
    if ligne is None or not ligne["actif"] or not verifier_mot_de_passe(
        mot_de_passe, ligne["mot_de_passe_hash"]
    ):
        raise ErreurAuthentification(
            "Connexion refusée : nom d'utilisateur ou mot de passe incorrect."
        )
    return {
        "id": ligne["id"],
        "nom_utilisateur": ligne["nom_utilisateur"],
        "role": ligne["role"],
    }


# --- Jetons (JWT) ---------------------------------------------------------

def creer_jeton(utilisateur_id: int, role: str) -> tuple[str, str]:
    """Délivre un jeton signé (valable DUREE_JETON_S) et renvoie (jeton, jti).

    Le « jti » (JWT ID) est un identifiant aléatoire propre à CE jeton : la
    ligne correspondante de la table `sessions` (créée par ouvrir_session)
    permet au serveur de le révoquer ou de juger son inactivité.
    """
    maintenant = int(time.time())
    jti = secrets.token_hex(16)  # 32 caractères hexadécimaux aléatoires (stdlib)
    contenu = {
        "sub": str(utilisateur_id),  # « sub » = l'identifiant du sujet (l'utilisateur)
        "role": role,
        "jti": jti,                   # identifiant unique de session
        "iat": maintenant,            # émis à
        "exp": maintenant + config.DUREE_JETON_S,  # expire à
    }
    return jwt.encode(contenu, config.SECRET, algorithm="HS256"), jti


def decoder_jeton(jeton: str) -> dict:
    """Vérifie la signature et l'expiration d'un jeton ; renvoie {id, role, jti}.

    Un jeton émis avant la table `sessions` (sans jti) est refusé : chacun se
    reconnecte une fois après la mise à jour.
    """
    try:
        contenu = jwt.decode(jeton, config.SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ErreurAuthentification("Jeton invalide ou expiré.") from exc
    if "jti" not in contenu:
        raise ErreurAuthentification("Jeton invalide ou expiré.")
    return {
        "id": int(contenu["sub"]),
        "role": contenu["role"],
        "jti": contenu["jti"],
    }


# --- Sessions (table `sessions`) ------------------------------------------

def ouvrir_session(conn: sqlite3.Connection, utilisateur_id: int, jti: str) -> None:
    """Crée la ligne `sessions` d'une connexion : expire_le = maintenant + durée du jeton."""
    with transaction(conn):
        conn.execute(
            "INSERT INTO sessions (utilisateur_id, jti, expire_le)"
            " VALUES (?, ?, datetime('now', ?))",
            (utilisateur_id, jti, f"+{config.DUREE_JETON_S} seconds"),
        )


def valider_session(conn: sqlite3.Connection, jti: str) -> None:
    """Refuse un jti inconnu, révoqué, expiré ou inactif ; sinon met à jour
    `derniere_activite`. C'est LE contrôle d'inactivité côté serveur : chaque
    requête rafraîchit la ligne, et au-delà de DUREE_INACTIVITE_S sans requête
    le jeton est rejeté, même si sa signature et son expiration sont valables.
    """
    ligne = conn.execute(
        "SELECT revoquee_le FROM sessions WHERE jti = ?", (jti,)
    ).fetchone()
    if ligne is None:
        raise ErreurAuthentification("Session inconnue : reconnectez-vous.")
    if ligne["revoquee_le"]:
        raise ErreurAuthentification("Session révoquée : reconnectez-vous.")
    encore_valable = conn.execute(
        "SELECT 1 FROM sessions WHERE jti = ? AND expire_le > datetime('now')"
        " AND derniere_activite >= datetime('now', ?)",
        (jti, f"-{config.DUREE_INACTIVITE_S} seconds"),
    ).fetchone()
    if encore_valable is None:
        raise ErreurAuthentification("Session expirée : reconnectez-vous.")
    with transaction(conn):
        conn.execute(
            "UPDATE sessions SET derniere_activite = datetime('now') WHERE jti = ?",
            (jti,),
        )


def revoquer_session(conn: sqlite3.Connection, jti: str) -> int:
    """Révoque UNE session précise (déconnexion de l'appareil qui porte le jeton)."""
    with transaction(conn):
        curseur = conn.execute(
            "UPDATE sessions SET revoquee_le = datetime('now')"
            " WHERE jti = ? AND revoquee_le = ''",
            (jti,),
        )
    return curseur.rowcount


def revoquer_sessions_sans_commit(conn: sqlite3.Connection, utilisateur_id: int) -> int:
    """Révoque toutes les sessions actives d'un compte SANS valider : à utiliser
    au milieu d'une transaction (changement de mot de passe, désactivation…)."""
    curseur = conn.execute(
        "UPDATE sessions SET revoquee_le = datetime('now')"
        " WHERE utilisateur_id = ? AND revoquee_le = ''",
        (utilisateur_id,),
    )
    return curseur.rowcount


def revoquer_sessions(conn: sqlite3.Connection, utilisateur_id: int) -> int:
    """Révoque TOUTES les sessions actives d'un compte (changement ou
    réinitialisation du mot de passe, désactivation) : même un jeton copié
    dans un autre navigateur cesse immédiatement de fonctionner."""
    with transaction(conn):
        return revoquer_sessions_sans_commit(conn, utilisateur_id)


def revoquer_sessions_expirees(conn: sqlite3.Connection, utilisateur_id: int) -> int:
    """À la connexion : clôture les sessions DÉJÀ expirées du compte.

    Simple ménage pour que le futur tableau de bord « qui est connecté » (qui
    lira `derniere_activite`) ne voie pas de vieilles lignes comme actives.
    """
    with transaction(conn):
        curseur = conn.execute(
            "UPDATE sessions SET revoquee_le = datetime('now')"
            " WHERE utilisateur_id = ? AND revoquee_le = ''"
            " AND expire_le <= datetime('now')",
            (utilisateur_id,),
        )
    return curseur.rowcount


def lister_sessions_actives(conn: sqlite3.Connection) -> list[dict]:
    """Les sessions encore valables : non révoquées, non expirées, actives
    depuis moins de DUREE_INACTIVITE_S. Une ligne par appareil / jeton.
    """
    lignes = conn.execute(
        """
        SELECT s.id, s.utilisateur_id, u.nom_utilisateur, u.role,
               s.cree_le, s.derniere_activite, s.expire_le
        FROM sessions s
        JOIN utilisateurs u ON u.id = s.utilisateur_id
        WHERE s.revoquee_le = ''
          AND s.expire_le > datetime('now')
          AND s.derniere_activite >= datetime('now', ?)
          AND u.actif = 1
        ORDER BY s.derniere_activite DESC
        """,
        (f"-{config.DUREE_INACTIVITE_S} seconds",),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def exiger_role(utilisateur: dict, role_requis: str) -> dict:
    """Refuse si l'utilisateur courant n'a pas le rôle requis."""
    if utilisateur["role"] != role_requis:
        raise ErreurAutorisation(f"Cette action est réservée aux {role_requis}s.")
    return utilisateur


# --- Limite anti force-brute (en mémoire, un seul processus) ----------------
# Clé = « nom|adresse ». On mémorise l'horodatage des échecs récents.

_ECHECS: dict[str, list[float]] = defaultdict(list)


def enregistrer_echec_connexion(cle: str) -> int:
    """Note un échec de connexion et renvoie le nombre d'échecs dans la fenêtre."""
    maintenant = time.time()
    _ECHECS[cle] = [t for t in _ECHECS[cle] if maintenant - t < config.FENETRE_ECHECS_S]
    _ECHECS[cle].append(maintenant)
    return len(_ECHECS[cle])


def reinitialiser_echecs_connexion(cle: str) -> None:
    _ECHECS.pop(cle, None)


def trop_de_tentatives(cle: str) -> bool:
    """Vrai si la clé a dépassé la limite dans la fenêtre."""
    maintenant = time.time()
    _ECHECS[cle] = [t for t in _ECHECS[cle] if maintenant - t < config.FENETRE_ECHECS_S]
    return len(_ECHECS[cle]) >= config.MAX_ECHECS_CONNEXION


# --- Comptes (gestion) -------------------------------------------------------

def compte_existe(conn: sqlite3.Connection, utilisateur_id: int) -> bool:
    """Vrai si le compte existe toujours (révocation de session sinon)."""
    ligne = conn.execute(
        "SELECT 1 FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    return ligne is not None


def droits_utilisateur(conn: sqlite3.Connection, utilisateur_id: int) -> dict | None:
    """Les droits courants du compte (nom, rôle + modules + permissions), ou None si
    supprimé OU désactivé (la session est alors révoquée)."""
    ligne = conn.execute(
        "SELECT nom_utilisateur, role, modules, modules_explicites, permissions,"
        " permissions_explicites, actif FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    if ligne is None or not ligne["actif"]:
        return None
    return {
        "nom_utilisateur": ligne["nom_utilisateur"],
        "role": ligne["role"],
        "modules": modules_utilisateur_depuis_ligne(ligne),
        "permissions": permissions_utilisateur_depuis_ligne(ligne),
    }


def modules_utilisateur_depuis_ligne(ligne: sqlite3.Row) -> list[str]:
    """Les modules résolus d'une ligne utilisateur.

    modules_explicites = 0 → préréglage du rôle ;
    modules_explicites = 1 → la liste explicite (vide = aucun module).
    """
    if ligne["modules_explicites"]:
        return [
            m.strip() for m in ligne["modules"].split(",")
            if m.strip() in MODULES_DISPONIBLES
        ]
    return list(MODULES_PAR_ROLE.get(ligne["role"], ()))


def permissions_utilisateur_depuis_ligne(ligne: sqlite3.Row) -> list[str]:
    """Les permissions résolues d'une ligne utilisateur.

    permissions_explicites = 0 → préréglage du rôle ;
    permissions_explicites = 1 → la liste explicite (vide = aucune opération).
    """
    if ligne["permissions_explicites"]:
        return [
            p.strip() for p in ligne["permissions"].split(",")
            if p.strip() in PERMISSIONS_DISPONIBLES
        ]
    return list(PERMISSIONS_PAR_ROLE.get(ligne["role"], ()))


def modules_utilisateur(conn: sqlite3.Connection, utilisateur_id: int) -> list[str]:
    ligne = conn.execute(
        "SELECT role, modules, modules_explicites FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    if ligne is None:
        return []
    return modules_utilisateur_depuis_ligne(ligne)


def permissions_utilisateur(conn: sqlite3.Connection, utilisateur_id: int) -> list[str]:
    ligne = conn.execute(
        "SELECT role, permissions, permissions_explicites FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    if ligne is None:
        return []
    return permissions_utilisateur_depuis_ligne(ligne)


def compter_autres_pharmaciens_actifs(
    conn: sqlite3.Connection, utilisateur_id: int
) -> int:
    """Le nombre d'AUTRES pharmaciens actifs (hors le compte désigné).

    Sert à protéger le dernier pharmacien actif : il reste toujours au moins
    un compte capable de se connecter avec les droits du rôle.
    """
    lignes = conn.execute(
        "SELECT 1 FROM utilisateurs WHERE id != ? AND role = 'pharmacien' AND actif = 1",
        (utilisateur_id,),
    ).fetchall()
    return len(lignes)


def compter_autres_gestionnaires_actifs(
    conn: sqlite3.Connection, utilisateur_id: int
) -> int:
    """Le nombre d'AUTRES pharmaciens actifs dont les permissions résolues
    contiennent « gerer_acces » (hors le compte désigné).

    Sert à garantir qu'il reste toujours au moins un pharmacien actif capable
    de gérer les accès (sinon plus personne ne pourrait administrer les comptes).
    """
    lignes = conn.execute(
        "SELECT role, permissions, permissions_explicites FROM utilisateurs"
        " WHERE id != ? AND role = 'pharmacien' AND actif = 1",
        (utilisateur_id,),
    ).fetchall()
    return sum(
        1 for ligne in lignes
        if "gerer_acces" in permissions_utilisateur_depuis_ligne(ligne)
    )


def definir_modules(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    modules: list[str],
    *,
    par_utilisateur_id: int | None = None,
) -> dict:
    """Définit la liste explicite des modules d'un compte (permission « gerer_acces »).

    Une liste vide signifie « aucun module » : elle remplace le préréglage du
    rôle au lieu d'y revenir (modules_explicites = 1).
    """
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    modules = _valider_modules(modules)
    valeur = ",".join(modules)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET modules = ?, modules_explicites = 1 WHERE id = ?",
            (valeur, utilisateur_id),
        )
        journaliser_sans_commit(
            conn, par_utilisateur_id, "definition_modules",
            f"Modules de « {ligne['nom_utilisateur']} » : "
            f"{valeur if valeur else '(aucun module)'}",
        )
    return {
        "id": utilisateur_id,
        "nom_utilisateur": ligne["nom_utilisateur"],
        "modules": modules_utilisateur(conn, utilisateur_id),
    }


def definir_permissions(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    permissions: list[str],
    *,
    par_utilisateur_id: int | None = None,
) -> dict:
    """Définit la liste explicite des opérations autorisées à un compte.

    Une liste vide signifie « aucune opération » : elle remplace le préréglage
    du rôle au lieu d'y revenir (permissions_explicites = 1). Protection : on
    refuse de retirer « gerer_acces » au dernier pharmacien actif qui la détient.
    """
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    permissions = _valider_permissions(permissions)
    if ligne["role"] == "caissier":
        interdites = [p for p in permissions if p in PERMISSIONS_INTERDITES_CAISSIER]
        if interdites:
            raise ValueError(
                "Règle réglementaire : un caissier ne peut pas recevoir les "
                f"permissions {', '.join(interdites)}."
            )
    if (
        ligne["role"] == "pharmacien"
        and ligne["actif"]
        and "gerer_acces" not in permissions
        and compter_autres_gestionnaires_actifs(conn, utilisateur_id) == 0
    ):
        raise ValueError(
            f"Refusé : « {ligne['nom_utilisateur']} » est le dernier pharmacien actif "
            "à gérer les accès (permission « gerer_acces »)."
        )
    valeur = ",".join(permissions)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET permissions = ?, permissions_explicites = 1"
            " WHERE id = ?",
            (valeur, utilisateur_id),
        )
        journaliser_sans_commit(
            conn, par_utilisateur_id, "definition_permissions",
            f"Opérations de « {ligne['nom_utilisateur']} » : "
            f"{valeur if valeur else '(aucune opération)'}",
        )
    return {
        "id": utilisateur_id,
        "nom_utilisateur": ligne["nom_utilisateur"],
        "permissions": permissions_utilisateur(conn, utilisateur_id),
    }


def lister_utilisateurs(conn: sqlite3.Connection) -> list[dict]:
    """Les comptes SANS le hachage des mots de passe (jamais exposé)."""
    lignes = conn.execute(
        "SELECT id, nom_utilisateur, role, peut_encaisser, modules, modules_explicites,"
        " permissions, permissions_explicites, actif, cree_le"
        " FROM utilisateurs ORDER BY nom_utilisateur"
    ).fetchall()
    return [
        {
            "id": ligne["id"],
            "nom_utilisateur": ligne["nom_utilisateur"],
            "role": ligne["role"],
            "modules": modules_utilisateur_depuis_ligne(ligne),
            "modules_explicites": bool(ligne["modules_explicites"]),
            "permissions": permissions_utilisateur_depuis_ligne(ligne),
            "permissions_explicites": bool(ligne["permissions_explicites"]),
            "actif": bool(ligne["actif"]),
            "cree_le": ligne["cree_le"],
        }
        for ligne in lignes
    ]


def basculer_activation(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    actif: bool,
    *,
    par_utilisateur_id: int | None = None,
) -> dict:
    """Active ou désactive un compte (la désactivation révoque les sessions).

    Protection : impossible de désactiver le dernier pharmacien actif, ni le
    seul pharmacien actif qui gère les accès (sinon plus personne ne pourrait
    administrer les comptes).
    """
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    if not actif and ligne["role"] == "pharmacien" and ligne["actif"]:
        if compter_autres_pharmaciens_actifs(conn, utilisateur_id) == 0:
            raise ValueError(
                f"Refusé : « {ligne['nom_utilisateur']} » est le dernier pharmacien "
                "actif. Impossible de le désactiver."
            )
        if (
            "gerer_acces" in permissions_utilisateur_depuis_ligne(ligne)
            and compter_autres_gestionnaires_actifs(conn, utilisateur_id) == 0
        ):
            raise ValueError(
                f"Refusé : « {ligne['nom_utilisateur']} » est le seul pharmacien actif "
                "à gérer les accès (permission « gerer_acces »). Impossible de le "
                "désactiver."
            )
    valeur = 1 if actif else 0
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET actif = ? WHERE id = ?", (valeur, utilisateur_id)
        )
        # Désactiver un compte révoque toutes ses sessions (table `sessions`) :
        # un jeton déjà délivré est refusé à la prochaine requête, même copié.
        if not actif:
            revoquer_sessions_sans_commit(conn, utilisateur_id)
        journaliser_sans_commit(
            conn, par_utilisateur_id,
            "activation_compte" if actif else "desactivation_compte",
            f"Compte « {ligne['nom_utilisateur']} » {'activé' if actif else 'désactivé'}",
        )
    ligne = conn.execute(
        "SELECT id, nom_utilisateur, role, actif FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    return {**dict(ligne), "actif": bool(ligne["actif"])}


def changer_mot_de_passe(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    mot_de_passe_actuel: str,
    nouveau_mot_de_passe: str,
) -> None:
    """Change le mot de passe de l'utilisateur (il fournit l'actuel)."""
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None or not verifier_mot_de_passe(mot_de_passe_actuel, ligne["mot_de_passe_hash"]):
        raise ErreurAuthentification("Mot de passe actuel incorrect.")
    valider_mot_de_passe(nouveau_mot_de_passe)
    hache = hacher_mot_de_passe(nouveau_mot_de_passe)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET mot_de_passe_hash = ? WHERE id = ?",
            (hache, utilisateur_id),
        )
        # Le changement de mot de passe révoque TOUTES les sessions du compte,
        # y compris celle en cours : un jeton copié cesse de fonctionner et on
        # se reconnecte avec le nouveau mot de passe.
        revoquer_sessions_sans_commit(conn, utilisateur_id)
        journaliser_sans_commit(
            conn, utilisateur_id, "changement_mot_de_passe",
            f"Changement de mot de passe de « {ligne['nom_utilisateur']} »",
        )


def reinitialiser_mot_de_passe(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    nouveau_mot_de_passe: str,
    *,
    par_utilisateur_id: int | None = None,
) -> None:
    """Réinitialise le mot de passe d'un compte (permission « gerer_acces »)."""
    valider_mot_de_passe(nouveau_mot_de_passe)
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    hache = hacher_mot_de_passe(nouveau_mot_de_passe)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET mot_de_passe_hash = ? WHERE id = ?",
            (hache, utilisateur_id),
        )
        # Même règle que pour un changement volontaire : la réinitialisation
        # révoque toutes les sessions du compte.
        revoquer_sessions_sans_commit(conn, utilisateur_id)
        journaliser_sans_commit(
            conn, par_utilisateur_id, "reinitialisation_mot_de_passe",
            f"Réinitialisation du mot de passe de « {ligne['nom_utilisateur']} »",
        )


def lister_journal(
    conn: sqlite3.Connection,
    *,
    limite: int = 200,
    decalage: int = 0,
    auteur: str = "",
    action: str = "",
) -> list[dict]:
    """Les entrées d'audit, filtrables par auteur et par action.

    C'est l'outil de traçabilité : qui a fait quoi, quand. La pagination
    (limite + décalage) permet de remonter au-delà des 200 entrées par défaut,
    sans tout charger en mémoire.
    """
    if limite < 1:
        raise ValueError("La limite doit être un entier strictement positif.")
    if decalage < 0:
        raise ValueError("Le décalage doit être un entier positif ou nul.")
    conditions: list[str] = []
    parametres: list[object] = []
    if auteur.strip():
        # Le filtre lit le nom FIGÉ de la ligne (pas la table des comptes) :
        # une entrée reste attribuable même après la suppression du compte.
        conditions.append("LOWER(j.utilisateur_nom) = ?")
        parametres.append(auteur.strip().lower())
    if action.strip():
        conditions.append("j.action = ?")
        parametres.append(action.strip())
    requete = """
        SELECT j.id, j.utilisateur_id, j.utilisateur_nom, j.action, j.details,
               j.avant, j.apres, j.cree_le,
               COALESCE(NULLIF(j.utilisateur_nom, ''), '—') AS auteur
        FROM journal j
    """
    if conditions:
        requete += " WHERE " + " AND ".join(conditions)
    requete += " ORDER BY j.id DESC LIMIT ? OFFSET ?"
    parametres.extend([limite, decalage])
    lignes = conn.execute(requete, parametres).fetchall()
    return [dict(ligne) for ligne in lignes]


# --- Journal d'audit ------------------------------------------------------

def journaliser_sans_commit(
    conn: sqlite3.Connection,
    utilisateur_id: int | None,
    action: str,
    details: str = "",
    *,
    avant: int | None = None,
    apres: int | None = None,
) -> None:
    """Ajoute une entrée d'audit SANS valider : à utiliser au milieu d'une transaction.

    avant/apres : l'ancienne et la nouvelle quantité de stock quand l'action
    fait bouger le stock (vente, entrée, réception, inventaire) — None sinon.
    Ces colonnes sont protégées par le trigger append-only comme tout le reste.

    L'identifiant ET le nom de l'auteur sont FIGÉS dans la ligne (chantier G) :
    supprimer le compte plus tard ne change rien à l'audit — la table journal
    n'a aucune clé étrangère sur utilisateur_id.
    """
    nom = ""
    if utilisateur_id is not None:
        ligne = conn.execute(
            "SELECT nom_utilisateur FROM utilisateurs WHERE id = ?",
            (utilisateur_id,),
        ).fetchone()
        nom = ligne["nom_utilisateur"] if ligne else ""
    conn.execute(
        "INSERT INTO journal (utilisateur_id, utilisateur_nom, action, details, avant, apres)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (utilisateur_id, nom, action, details, avant, apres),
    )


def journaliser(
    conn: sqlite3.Connection,
    utilisateur_id: int | None,
    action: str,
    details: str = "",
    *,
    avant: int | None = None,
    apres: int | None = None,
) -> None:
    """Ajoute une entrée d'audit et valide l'écriture."""
    with transaction(conn):
        journaliser_sans_commit(
            conn, utilisateur_id, action, details, avant=avant, apres=apres
        )
