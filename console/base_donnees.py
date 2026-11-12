"""Accès à la base SQLite de la console (SA-06, schéma v2 depuis SA-07).

Aucun chemin de ce module ne pointe vers `serveur/data` : la base par défaut
est `console/data/console.db`, surchargeable par `CONSOLE_BASE`.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA_VERSION = 2


def _chemin_schema() -> Path:
    return Path(__file__).resolve().parent / "schema.sql"


def connexion(chemin: Path | None = None) -> sqlite3.Connection:
    """Ouvre la base de la console (WAL, lignes lisibles par nom)."""
    chemin = Path(chemin) if chemin is not None else config.CHEMIN_BASE
    chemin.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(chemin), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def lire_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _fixer_version(conn: sqlite3.Connection, version: int) -> None:
    if not isinstance(version, int) or version < 0:
        raise ValueError("La version de schéma doit être un entier ≥ 0.")
    conn.execute(f"PRAGMA user_version = {version}")


def initialiser_base(chemin: Path | None = None) -> None:
    """Crée les tables manquantes puis marque la base à la version courante.

    Une base plus récente que ce code n'est jamais rétrogradée.
    """
    conn = connexion(chemin)
    try:
        conn.executescript(_chemin_schema().read_text(encoding="utf-8"))
        version = lire_version(conn)
        if version < SCHEMA_VERSION:
            _fixer_version(conn, SCHEMA_VERSION)
        conn.commit()
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Valide tout le bloc, ou annule tout en cas d'exception."""
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()
