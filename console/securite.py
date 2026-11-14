"""Comptes opérateurs et jetons de la console (SA-06).

Mots de passe hachés avec bcrypt, jetons JWT signés par `CONSOLE_SECRET`.
Aucun rôle de la caisse (`pharmacien`, `vendeur`, …) n'existe ici : un compte
de la console est un opérateur Super admin.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from . import config
from .base_donnees import transaction

LONGUEUR_MIN_MOT_DE_PASSE = 8


class ErreurAuthentification(Exception):
    """Identifiants refusés (message volontairement uniforme)."""


class ErreurJeton(Exception):
    """Jeton absent, invalide, expiré ou d'un autre type."""


class NomDejaPris(Exception):
    """Un opérateur porte déjà ce nom."""


class DernierOperateurActif(Exception):
    """Impossible de désactiver le dernier opérateur actif."""


def valider_nom_utilisateur(nom_utilisateur: str) -> str:
    nom = nom_utilisateur.strip().lower()
    if not nom:
        raise ValueError("Le nom d'utilisateur est obligatoire.")
    if len(nom) > 64:
        raise ValueError("Le nom d'utilisateur est trop long (64 caractères maximum).")
    return nom


def valider_mot_de_passe(mot_de_passe: str) -> None:
    if len(mot_de_passe) < LONGUEUR_MIN_MOT_DE_PASSE:
        raise ValueError(
            "Le mot de passe doit contenir au moins "
            f"{LONGUEUR_MIN_MOT_DE_PASSE} caractères."
        )


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    return bcrypt.hashpw(
        mot_de_passe.encode("utf-8"),
        bcrypt.gensalt(rounds=config.COUT_BCRYPT),
    ).decode("utf-8")


def verifier_mot_de_passe(mot_de_passe: str, mot_de_passe_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            mot_de_passe.encode("utf-8"), mot_de_passe_hash.encode("utf-8")
        )
    except ValueError:
        # Empreinte illisible : on refuse, sans révéler pourquoi.
        return False


def compter_operateurs_actifs(conn: sqlite3.Connection) -> int:
    """Nombre d'opérateurs dont le compte est actif."""
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM operateurs WHERE actif = 1"
        ).fetchone()[0]
    )


def _journaliser_operateur(
    conn: sqlite3.Connection,
    *,
    operateur: str,
    action: str,
    cible: str | None = None,
    details: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO journal_console (operateur, action, cible, details) "
        "VALUES (?, ?, ?, ?)",
        (operateur, action, cible, details),
    )


def creer_operateur(
    conn: sqlite3.Connection, nom_utilisateur: str, mot_de_passe: str
) -> int:
    """Crée un opérateur et renvoie son identifiant ; le nom est unique."""
    nom = valider_nom_utilisateur(nom_utilisateur)
    valider_mot_de_passe(mot_de_passe)
    hache = hacher_mot_de_passe(mot_de_passe)
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO operateurs (nom_utilisateur, mot_de_passe_hash) "
                "VALUES (?, ?)",
                (nom, hache),
            )
        return int(curseur.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise NomDejaPris("Ce nom d'utilisateur existe déjà.") from exc


def creer_operateur_journalise(
    conn: sqlite3.Connection,
    nom_utilisateur: str,
    mot_de_passe: str,
    *,
    par_operateur: str,
) -> int:
    """Crée un opérateur et écrit une ligne dans `journal_console`."""
    nom_auteur = par_operateur.strip()
    if not nom_auteur:
        raise ValueError("L'opérateur auteur est obligatoire.")
    nom = valider_nom_utilisateur(nom_utilisateur)
    valider_mot_de_passe(mot_de_passe)
    hache = hacher_mot_de_passe(mot_de_passe)
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO operateurs (nom_utilisateur, mot_de_passe_hash) "
                "VALUES (?, ?)",
                (nom, hache),
            )
            identifiant = int(curseur.lastrowid)
            _journaliser_operateur(
                conn,
                operateur=nom_auteur,
                action="creation_operateur",
                cible=nom,
                details=f"Création de l'opérateur « {nom} ».",
            )
    except sqlite3.IntegrityError as exc:
        raise NomDejaPris("Ce nom d'utilisateur existe déjà.") from exc
    return identifiant


def desactiver_operateur(
    conn: sqlite3.Connection,
    operateur_id: int,
    *,
    par_operateur: str,
) -> dict:
    """Désactive un opérateur ; ses jetons ne passent plus `operateur_courant`."""
    nom_auteur = par_operateur.strip()
    if not nom_auteur:
        raise ValueError("L'opérateur auteur est obligatoire.")
    ligne = conn.execute(
        "SELECT id, nom_utilisateur, actif FROM operateurs WHERE id = ?",
        (operateur_id,),
    ).fetchone()
    if ligne is None:
        raise ValueError(f"Aucun opérateur avec l'identifiant {operateur_id}.")
    if not ligne["actif"]:
        return {
            "id": int(ligne["id"]),
            "nom_utilisateur": ligne["nom_utilisateur"],
            "actif": False,
        }
    if compter_operateurs_actifs(conn) <= 1:
        raise DernierOperateurActif(
            f"Refusé : « {ligne['nom_utilisateur']} » est le dernier opérateur "
            "actif. Impossible de le désactiver."
        )
    with transaction(conn):
        conn.execute(
            "UPDATE operateurs SET actif = 0 WHERE id = ?", (operateur_id,)
        )
        _journaliser_operateur(
            conn,
            operateur=nom_auteur,
            action="desactivation_operateur",
            cible=ligne["nom_utilisateur"],
            details=(
                f"Désactivation de l'opérateur « {ligne['nom_utilisateur']} »."
            ),
        )
    return {
        "id": int(ligne["id"]),
        "nom_utilisateur": ligne["nom_utilisateur"],
        "actif": False,
    }


def authentifier(
    conn: sqlite3.Connection, nom_utilisateur: str, mot_de_passe: str
) -> dict:
    """Vérifie les identifiants et renvoie {id, nom_utilisateur}.

    Le même message couvre le compte inconnu, le mot de passe faux et le compte
    désactivé : on ne révèle jamais l'existence d'un compte.
    """
    nom = nom_utilisateur.strip().lower()
    ligne = conn.execute(
        "SELECT * FROM operateurs WHERE nom_utilisateur = ?", (nom,)
    ).fetchone()
    if (
        ligne is None
        or not ligne["actif"]
        or not verifier_mot_de_passe(mot_de_passe, ligne["mot_de_passe_hash"])
    ):
        raise ErreurAuthentification(
            "Nom d'utilisateur ou mot de passe incorrect."
        )
    return {"id": int(ligne["id"]), "nom_utilisateur": ligne["nom_utilisateur"]}


def creer_jeton(operateur: dict) -> str:
    """Jeton JWT signé, valable `CONSOLE_DUREE_JETON` secondes."""
    maintenant = datetime.now(timezone.utc)
    charge = {
        "sub": str(operateur["id"]),
        "nom_utilisateur": operateur["nom_utilisateur"],
        "type": "console",
        "iat": maintenant,
        "exp": maintenant + timedelta(seconds=config.DUREE_JETON_S),
    }
    return jwt.encode(charge, config.SECRET, algorithm="HS256")


def decoder_jeton(jeton: str) -> dict:
    """Décode un jeton de console ; refuse tout autre type de jeton."""
    try:
        charge = jwt.decode(jeton, config.SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ErreurJeton("Jeton invalide ou expiré.") from exc
    if charge.get("type") != "console":
        raise ErreurJeton("Jeton invalide ou expiré.")
    sub = charge.get("sub")
    if not isinstance(sub, str) or not sub.isdigit():
        raise ErreurJeton("Jeton invalide ou expiré.")
    return charge
