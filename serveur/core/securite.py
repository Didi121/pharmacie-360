"""Sécurité : comptes, mots de passe hachés, rôles et jetons de connexion.

Principes :
- Les mots de passe ne sont JAMAIS stockés en clair (hachage bcrypt).
- La connexion délivre un jeton signé (JWT), valable une durée limitée.
- Deux rôles : « pharmacien » (tous les droits) et « vendeur » (ventes + lecture du stock).
"""
from __future__ import annotations

import sqlite3
import time

import bcrypt
import jwt

from . import config
from .base_donnees import transaction

ROLES: tuple[str, ...] = ("pharmacien", "vendeur", "caissier")
LONGUEUR_MIN_MOT_DE_PASSE = 8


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
) -> int:
    """Crée un compte et renvoie son identifiant."""
    nom = valider_nom_utilisateur(nom_utilisateur)
    valider_mot_de_passe(mot_de_passe)
    valider_role(role)
    hache = hacher_mot_de_passe(mot_de_passe)
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role) VALUES (?, ?, ?)",
                (nom, hache, role),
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
    if ligne is None or not verifier_mot_de_passe(mot_de_passe, ligne["mot_de_passe_hash"]):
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
