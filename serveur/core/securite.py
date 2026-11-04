"""Sécurité : comptes, mots de passe hachés, rôles et jetons de connexion.

Principes :
- Les mots de passe ne sont JAMAIS stockés en clair (hachage bcrypt).
- La connexion délivre un jeton signé (JWT), valable une durée limitée.
- Deux rôles : « pharmacien » (tous les droits) et « vendeur » (ventes + lecture du stock).
"""
from __future__ import annotations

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
# Chaque compte a une liste de modules (écrans) : vide = préréglage du rôle,
# sinon liste explicite définie par l'administrateur (écran 👥 Comptes).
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
# sensibles (écritures). Un compte non-pharmacien ne peut exécuter une opération
# que si elle figure dans sa liste (ou dans le préréglage de son rôle).
PERMISSIONS_DISPONIBLES: tuple[str, ...] = (
    "ajouter_produit", "modifier_produit", "supprimer_produit",
    "entree_stock", "inventaire",
    "annuler_vente",
    "creer_compte", "reinitialiser_mot_de_passe", "gerer_acces",
    "ajouter_fournisseur", "modifier_fournisseur", "supprimer_fournisseur",
    "creer_commande", "envoyer_commande", "recevoir_commande",
    "gerer_produits_controles",   # vente de stupéfiants/psychotropes
)
PERMISSIONS_PAR_ROLE: dict[str, tuple[str, ...]] = {
    "pharmacien": PERMISSIONS_DISPONIBLES,
    "vendeur": (),
    "caissier": (),
    # L'assistant (assistant pharmacien) peut dispenser les produits contrôlés.
    "assistant": ("gerer_produits_controles",),
}
# Règle réglementaire (inspirée d'officine-erp) : un caissier ne reçoit JAMAIS
# une permission liée aux produits contrôlés.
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
        raise ErreurAuthentification("Nom d'utilisateur ou mot de passe incorrect.")
    return {
        "id": ligne["id"],
        "nom_utilisateur": ligne["nom_utilisateur"],
        "role": ligne["role"],
    }


# --- Jetons (JWT) ---------------------------------------------------------

def creer_jeton(utilisateur_id: int, role: str) -> str:
    """Délivre un jeton signé, valable DUREE_JETON_S secondes."""
    maintenant = int(time.time())
    contenu = {
        "sub": str(utilisateur_id),  # « sub » = l'identifiant du sujet (l'utilisateur)
        "role": role,
        "iat": maintenant,            # émis à
        "exp": maintenant + config.DUREE_JETON_S,  # expire à
    }
    return jwt.encode(contenu, config.SECRET, algorithm="HS256")


def decoder_jeton(jeton: str) -> dict:
    """Vérifie la signature et l'expiration d'un jeton ; renvoie {id, role}."""
    try:
        contenu = jwt.decode(jeton, config.SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ErreurAuthentification("Jeton invalide ou expiré.") from exc
    return {"id": int(contenu["sub"]), "role": contenu["role"]}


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
    """Les droits courants du compte (rôle + modules + permissions), ou None si
    supprimé OU désactivé (la session est alors révoquée)."""
    ligne = conn.execute(
        "SELECT role, modules, permissions, actif FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    if ligne is None or not ligne["actif"]:
        return None
    return {
        "role": ligne["role"],
        "modules": modules_utilisateur_depuis_ligne(ligne),
        "permissions": permissions_utilisateur_depuis_ligne(ligne),
    }


def modules_utilisateur_depuis_ligne(ligne: sqlite3.Row) -> list[str]:
    """Les modules résolus d'une ligne utilisateur (explicite ou préréglage du rôle)."""
    if ligne["modules"]:
        explicites = [
            m.strip() for m in ligne["modules"].split(",")
            if m.strip() in MODULES_DISPONIBLES
        ]
        if explicites:
            return explicites
    return list(MODULES_PAR_ROLE.get(ligne["role"], ()))


def permissions_utilisateur_depuis_ligne(ligne: sqlite3.Row) -> list[str]:
    """Les permissions résolues d'une ligne utilisateur (explicite ou préréglage du rôle)."""
    if ligne["permissions"]:
        explicites = [
            p.strip() for p in ligne["permissions"].split(",")
            if p.strip() in PERMISSIONS_DISPONIBLES
        ]
        if explicites:
            return explicites
    return list(PERMISSIONS_PAR_ROLE.get(ligne["role"], ()))


def modules_utilisateur(conn: sqlite3.Connection, utilisateur_id: int) -> list[str]:
    ligne = conn.execute(
        "SELECT role, modules FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        return []
    return modules_utilisateur_depuis_ligne(ligne)


def permissions_utilisateur(conn: sqlite3.Connection, utilisateur_id: int) -> list[str]:
    ligne = conn.execute(
        "SELECT role, permissions FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        return []
    return permissions_utilisateur_depuis_ligne(ligne)


def definir_modules(
    conn: sqlite3.Connection,
    utilisateur_id: int,
    modules: list[str],
    *,
    par_utilisateur_id: int | None = None,
) -> dict:
    """Définit la liste explicite des modules d'un compte (réservé aux pharmaciens)."""
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    modules = _valider_modules(modules)
    valeur = ",".join(modules)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET modules = ? WHERE id = ?",
            (valeur, utilisateur_id),
        )
        journaliser_sans_commit(
            conn, par_utilisateur_id, "definition_modules",
            f"Modules de « {ligne['nom_utilisateur']} » : "
            f"{valeur if valeur else '(préréglage du rôle ' + ligne['role'] + ')'}",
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
    """Définit la liste explicite des opérations autorisées à un compte (admin)."""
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
    valeur = ",".join(permissions)
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET permissions = ? WHERE id = ?",
            (valeur, utilisateur_id),
        )
        journaliser_sans_commit(
            conn, par_utilisateur_id, "definition_permissions",
            f"Opérations de « {ligne['nom_utilisateur']} » : "
            f"{valeur if valeur else '(préréglage du rôle ' + ligne['role'] + ')'}",
        )
    return {
        "id": utilisateur_id,
        "nom_utilisateur": ligne["nom_utilisateur"],
        "permissions": permissions_utilisateur(conn, utilisateur_id),
    }


def lister_utilisateurs(conn: sqlite3.Connection) -> list[dict]:
    """Les comptes SANS le hachage des mots de passe (jamais exposé)."""
    lignes = conn.execute(
        "SELECT id, nom_utilisateur, role, peut_encaisser, modules, permissions, actif, cree_le"
        " FROM utilisateurs ORDER BY nom_utilisateur"
    ).fetchall()
    return [
        {
            "id": ligne["id"],
            "nom_utilisateur": ligne["nom_utilisateur"],
            "role": ligne["role"],
            "modules": modules_utilisateur_depuis_ligne(ligne),
            "permissions": permissions_utilisateur_depuis_ligne(ligne),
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
    """Active ou désactive un compte (la désactivation révoque les sessions)."""
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun compte avec l'identifiant {utilisateur_id}.")
    valeur = 1 if actif else 0
    with transaction(conn):
        conn.execute(
            "UPDATE utilisateurs SET actif = ? WHERE id = ?", (valeur, utilisateur_id)
        )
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
    """Réinitialise le mot de passe d'un compte (réservé aux pharmaciens)."""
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
        conditions.append("u.nom_utilisateur = ?")
        parametres.append(auteur.strip().lower())
    if action.strip():
        conditions.append("j.action = ?")
        parametres.append(action.strip())
    requete = """
        SELECT j.id, j.action, j.details, j.cree_le,
               COALESCE(u.nom_utilisateur, '—') AS auteur
        FROM journal j
        LEFT JOIN utilisateurs u ON u.id = j.utilisateur_id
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
) -> None:
    """Ajoute une entrée d'audit SANS valider : à utiliser au milieu d'une transaction."""
    conn.execute(
        "INSERT INTO journal (utilisateur_id, action, details) VALUES (?, ?, ?)",
        (utilisateur_id, action, details),
    )


def journaliser(
    conn: sqlite3.Connection,
    utilisateur_id: int | None,
    action: str,
    details: str = "",
) -> None:
    """Ajoute une entrée d'audit et valide l'écriture."""
    with transaction(conn):
        journaliser_sans_commit(conn, utilisateur_id, action, details)
