"""Versionnage du schéma SQLite (chantier R, issue #46).

Le numéro de schéma vit dans ``PRAGMA user_version`` (entier géré par SQLite).
Les migrations sont numérotées, séquentielles et idempotentes : chacune
s'applique au plus une fois, dans une transaction logique, puis incrémente
``user_version``.

La version 1 correspond à l'état du schéma au moment de l'introduction de ce
module (novembre 2026) : les bases existantes sont simplement marquées à 1
après avoir rejoué les ALTER déjà idempotents de ``base_donnees._migrations``.
Les bases neuves passent par ``schema.sql`` puis la même migration 1.
"""
from __future__ import annotations

import sqlite3

# Version courante du schéma. À incrémenter UNIQUEMENT en ajoutant une
# migration numérotée ci-dessous — jamais en réécrivant l'historique.
SCHEMA_VERSION = 1


def lire_version(conn: sqlite3.Connection) -> int:
    """Le numéro de schéma actuel de la base ouverte."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _fixer_version(conn: sqlite3.Connection, version: int) -> None:
    # PRAGMA user_version = N n'accepte pas de paramètre lié : l'entier est
    # validé ici avant d'être interpolé.
    if not isinstance(version, int) or version < 0:
        raise ValueError("La version de schéma doit être un entier ≥ 0.")
    conn.execute(f"PRAGMA user_version = {version}")


def _migration_1(conn: sqlite3.Connection) -> None:
    """État courant du schéma (ALTER idempotents déjà connus)."""
    # Import local pour éviter une dépendance circulaire au chargement du module.
    from . import base_donnees
    base_donnees._migrations(conn)


# Liste ordonnée : l'indice 0 = migration vers la version 1, etc.
_MIGRATIONS = (
    _migration_1,
)


def appliquer(conn: sqlite3.Connection) -> int:
    """Applique les migrations manquantes et renvoie la version finale.

    Relancer l'initialisation ne rejoue rien si ``user_version`` est déjà à jour.
    """
    version = lire_version(conn)
    if version > SCHEMA_VERSION:
        # Base plus récente que ce code : on n'y touche pas.
        return version
    while version < SCHEMA_VERSION:
        suivante = version + 1
        _MIGRATIONS[suivante - 1](conn)
        _fixer_version(conn, suivante)
        version = suivante
    return version
