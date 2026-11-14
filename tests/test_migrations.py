"""Versionnage du schéma — chantier R (issue #46)."""
from serveur.core import base_donnees, migrations


def test_base_neuve_arrive_a_la_version_courante(tmp_path):
    chemin = tmp_path / "neuve.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.lire_version(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicaments'"
        ).fetchone()
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicaments_fts'"
        ).fetchone()
    finally:
        conn.close()


def test_reinitialiser_ne_rejoue_rien(tmp_path):
    chemin = tmp_path / "stable.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        v1 = migrations.lire_version(conn)
        n1 = conn.execute("SELECT COUNT(*) FROM medicaments").fetchone()[0]
    finally:
        conn.close()
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.lire_version(conn) == v1
        assert conn.execute("SELECT COUNT(*) FROM medicaments").fetchone()[0] == n1
    finally:
        conn.close()


def test_base_ancienne_sans_version_est_marquee(tmp_path):
    """Une base créée sans user_version (0) reçoit la version courante."""
    chemin = tmp_path / "ancienne.db"
    conn = base_donnees.connexion(chemin)
    try:
        conn.executescript(
            (base_donnees._chemin_schema()).read_text(encoding="utf-8")
        )
        conn.execute("PRAGMA user_version = 0")
        conn.commit()
        assert migrations.lire_version(conn) == 0
    finally:
        conn.close()
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.lire_version(conn) == migrations.SCHEMA_VERSION
    finally:
        conn.close()
