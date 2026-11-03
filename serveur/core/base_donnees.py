"""Gestion de la connexion à la base SQLite.

Une seule base, côté serveur. Le mode WAL permet de lire pendant qu'on écrit,
et les clés étrangères sont activées pour garantir l'intégrité des relations.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config


def _chemin_schema() -> Path:
    return Path(__file__).resolve().parent / "schema.sql"


def connexion(chemin: Path | None = None) -> sqlite3.Connection:
    """Ouvre une connexion SQLite correctement configurée.

    - WAL : lectures et écritures simultanées sans blocage.
    - foreign_keys : les relations entre tables sont vérifiées.
    - row_factory : chaque ligne se lit par nom de colonne (ligne["nom"]).
    """
    # config.CHEMIN_BASE est relu à chaque appel : les tests peuvent le rediriger
    # vers une base temporaire.
    chemin = chemin or config.CHEMIN_BASE
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False : FastAPI peut exécuter une route asynchrone dans un
    # autre thread que la dépendance qui a ouvert la connexion. Sans danger ici :
    # chaque requête possède SA propre connexion (jamais d'accès concurrent).
    conn = sqlite3.connect(str(chemin), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialiser_base(chemin: Path | None = None) -> None:
    """Crée les tables si elles n'existent pas encore (sans rien écraser),
    puis applique les migrations légères (colonnes ajoutées au fil des versions)."""
    conn = connexion(chemin)
    try:
        conn.executescript(_chemin_schema().read_text(encoding="utf-8"))
        _migrations(conn)
        conn.commit()
    finally:
        conn.close()


def _migrations(conn: sqlite3.Connection) -> None:
    """Migrations légères : ajoute les colonnes manquantes aux bases existantes."""
    colonnes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(utilisateurs)")}
    if "peut_encaisser" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN peut_encaisser INTEGER NOT NULL DEFAULT 1"
        )
    if "modules" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN modules TEXT NOT NULL DEFAULT ''"
        )
    if "permissions" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN permissions TEXT NOT NULL DEFAULT ''"
        )
    colonnes_ventes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(lignes_vente)")}
    if "prix_achat_min" not in colonnes_ventes:
        conn.execute(
            "ALTER TABLE lignes_vente ADD COLUMN prix_achat_min INTEGER NOT NULL DEFAULT 0"
        )
    colonnes_medicaments = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(medicaments)")}
    if "controle" not in colonnes_medicaments:
        conn.execute(
            "ALTER TABLE medicaments ADD COLUMN controle INTEGER NOT NULL DEFAULT 0"
        )
    colonnes_utilisateurs = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(utilisateurs)")}
    if "actif" not in colonnes_utilisateurs:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN actif INTEGER NOT NULL DEFAULT 1"
        )


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Valide toutes les écritures du bloc si tout se passe bien, sinon annule tout.

    sqlite3 ouvre une transaction implicite à la première écriture ; ce
    gestionnaire garantit qu'un ensemble d'écritures (ex. une vente complète)
    réussit entièrement ou pas du tout.
    """
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()
