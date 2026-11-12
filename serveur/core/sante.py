"""Instantanés techniques de santé (SA-03, schéma v4).

Un instantané ne contient **que** du technique : version de l'application,
version du schéma, taille du fichier de base, espace disque libre, nombre de
lignes en attente d'envoi et un code d'erreur choisi dans une liste fermée.
Jamais de prix, de client, de vente, de patient ni de registre — et jamais le
texte d'une exception (une erreur SQLite peut citer une donnée métier).

Aucun appel réseau : la fonction mesure, écrit l'instantané et l'empile dans la
file locale **dans la même transaction** (SA-05). L'envoi vers la console
viendra avec SA-10.
"""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from . import config, file_remontee, migrations
from .base_donnees import transaction

RACINE = Path(__file__).resolve().parents[2]
FICHIER_VERSION = RACINE / "VERSION"
VERSION_DEFAUT = "0.3.0"
PLAFOND = 48

# Liste FERMÉE. Un code inconnu est refusé : on ne recopie jamais le texte
# d'une exception dans la base.
CODES_ERREUR: tuple[str, ...] = ("", "sauvegarde_echouee", "envoi_refuse")


class ErreurSante(Exception):
    """Valeur invalide pour un instantané de santé."""


def version_application() -> str:
    """La version lue dans le fichier `VERSION` à la racine du projet."""
    try:
        version = FICHIER_VERSION.read_text(encoding="utf-8").strip()
    except OSError:
        return VERSION_DEFAUT
    return version or VERSION_DEFAUT


def _chemin_base(conn: sqlite3.Connection) -> Path:
    """Le fichier de la base ouverte par cette connexion (ou la config)."""
    for ligne in conn.execute("PRAGMA database_list"):
        nom, fichier = ligne[1], ligne[2]
        if nom == "main" and fichier:
            return Path(fichier)
    return Path(config.CHEMIN_BASE)


def mesurer(
    conn: sqlite3.Connection,
    *,
    file_attente: int | None = None,
    code_erreur: str = "",
) -> dict:
    """Mesure l'état technique, sans rien écrire et sans réseau.

    Sans valeur explicite, ``file_attente`` est la profondeur actuelle de la
    file locale (hors lignes définitivement bloquées).
    """
    if code_erreur not in CODES_ERREUR:
        raise ErreurSante(
            "Code d'erreur inconnu. Valeurs acceptées : "
            + ", ".join(repr(code) for code in CODES_ERREUR)
            + "."
        )
    if file_attente is None:
        file_attente = file_remontee.compter_en_attente(conn)
    if not isinstance(file_attente, int) or file_attente < 0:
        raise ErreurSante("Le nombre de lignes en attente doit être un entier positif.")

    chemin = _chemin_base(conn)
    try:
        taille_base = max(0, int(chemin.stat().st_size))
    except OSError:
        taille_base = 0
    try:
        espace_libre = max(0, int(shutil.disk_usage(chemin.parent).free))
    except OSError:
        espace_libre = 0

    return {
        "version_application": version_application(),
        "version_schema": migrations.lire_version(conn),
        "etat": "ok" if not code_erreur else "attention",
        "taille_base_octets": taille_base,
        "espace_disque_libre_octets": espace_libre,
        "file_attente": file_attente,
        "code_erreur": code_erreur,
    }


def enregistrer_instantane(
    conn: sqlite3.Connection,
    *,
    file_attente: int | None = None,
    code_erreur: str = "",
) -> dict:
    """Mesure, enregistre, empile puis renvoie l'instantané (48 lignes gardées).

    L'instantané et sa ligne de file sont écrits dans la même transaction : si
    l'empilement échoue, l'instantané n'existe pas non plus.
    """
    instantane = mesurer(conn, file_attente=file_attente, code_erreur=code_erreur)
    with transaction(conn):
        curseur = conn.execute(
            "INSERT INTO instantanes_sante (version_application, version_schema, "
            "etat, taille_base_octets, espace_disque_libre_octets, file_attente, "
            "code_erreur) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                instantane["version_application"],
                instantane["version_schema"],
                instantane["etat"],
                instantane["taille_base_octets"],
                instantane["espace_disque_libre_octets"],
                instantane["file_attente"],
                instantane["code_erreur"],
            ),
        )
        conn.execute(
            "DELETE FROM instantanes_sante WHERE id NOT IN "
            "(SELECT id FROM instantanes_sante ORDER BY id DESC LIMIT ?)",
            (PLAFOND,),
        )
        file_remontee.empiler_sans_commit(conn, "sante", dict(instantane))
    ligne = conn.execute(
        "SELECT * FROM instantanes_sante WHERE id = ?", (curseur.lastrowid,)
    ).fetchone()
    assert ligne is not None  # la transaction vient de l'insérer
    return dict(ligne)
