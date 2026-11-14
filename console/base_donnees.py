"""Accès à la base SQLite de la console (SA-06, schéma v8 depuis SA-15).

Aucun chemin de ce module ne pointe vers `serveur/data` : la base par défaut
est `console/data/console.db`, surchargeable par `CONSOLE_BASE`.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA_VERSION = 9


def _chemin_schema() -> Path:
    return Path(__file__).resolve().parent / "schema.sql"


def connexion(chemin: Path | None = None) -> sqlite3.Connection:
    """Ouvre la base de la console (WAL, lignes lisibles par nom)."""
    chemin = Path(chemin) if chemin is not None else config.CHEMIN_BASE
    chemin.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(chemin), timeout=5, check_same_thread=False)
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


def _colonnes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {
        ligne["name"]
        for ligne in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _migrer_v3(conn: sqlite3.Connection) -> None:
    """Ajoute la clé publique aux officines d'une base v2 (idempotent)."""
    if "cle_publique" not in _colonnes(conn, "officines"):
        conn.execute(
            "ALTER TABLE officines "
            "ADD COLUMN cle_publique TEXT NOT NULL DEFAULT ''"
        )


def _migrer_v9(conn: sqlite3.Connection) -> None:
    tables = {
        ligne[0]
        for ligne in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "acces_maintenance" not in tables:
        conn.executescript(
            """
            CREATE TABLE acces_maintenance (
                id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                officine_id        INTEGER NOT NULL REFERENCES officines(id),
                acces_officine_id  INTEGER NOT NULL,
                motif              TEXT NOT NULL,
                expire_le          TEXT NOT NULL,
                empreinte_jeton    TEXT NOT NULL,
                jeton_chiffre      TEXT NOT NULL DEFAULT '',
                ouvert_le          TEXT NOT NULL DEFAULT (datetime('now')),
                ferme_le           TEXT NOT NULL DEFAULT '',
                UNIQUE (officine_id, acces_officine_id)
            );
            CREATE INDEX acces_maintenance_actif
                ON acces_maintenance (officine_id, ferme_le);
            """
        )


def _migrer_v4(conn: sqlite3.Connection) -> None:
    """Ajoute la ville aux officines d'une base v3 (idempotent)."""
    if "ville" not in _colonnes(conn, "officines"):
        conn.execute(
            "ALTER TABLE officines ADD COLUMN ville TEXT NOT NULL DEFAULT ''"
        )


def initialiser_base(chemin: Path | None = None) -> None:
    """Crée les tables manquantes puis marque la base à la version courante.

    Une base plus récente que ce code n'est jamais rétrogradée. Les migrations
    de colonne sont idempotentes : une base neuve passe par le même chemin.
    """
    conn = connexion(chemin)
    try:
        conn.executescript(_chemin_schema().read_text(encoding="utf-8"))
        version = lire_version(conn)
        if version < 3:
            _migrer_v3(conn)
        if version < 4:
            _migrer_v4(conn)
        if version < 9:
            _migrer_v9(conn)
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
