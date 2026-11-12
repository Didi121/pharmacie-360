"""Trace locale des sauvegardes — SA-04 (issue #55).

Couvre la migration v4 → v5, l'empreinte SHA-256, la taille, le journal sans
chemin absolu, les codes d'erreur fermés, la copie conservée si l'écriture
échoue, le script complet et la rotation des 30 copies.
"""
import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from serveur.core import base_donnees, migrations, sauvegardes

RACINE = Path(__file__).resolve().parents[1]


def _lancer_script(base: Path, dossier: Path) -> subprocess.CompletedProcess:
    """Exécute scripts/sauvegarde.sh sur une base et un dossier temporaires."""
    env = os.environ.copy()
    env["PHARMACIE_BASE"] = str(base)
    env["PHARMACIE_SAUVEGARDES"] = str(dossier)
    env["PHARMACIE_PYTHON"] = sys.executable
    return subprocess.run(
        ["bash", str(RACINE / "scripts" / "sauvegarde.sh")],
        cwd=str(RACINE),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


# --- Migration -------------------------------------------------------------

def test_migration_v4_vers_v5(tmp_path):
    """Une base v4 sans table evenements_sauvegarde passe en v5 ; idempotent."""
    chemin = tmp_path / "v4.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE evenements_sauvegarde")
        conn.execute("PRAGMA user_version = 4")
        conn.commit()
        assert migrations.lire_version(conn) == 4
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='evenements_sauvegarde'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT COUNT(*) FROM evenements_sauvegarde"
        ).fetchone()[0] == 0
    finally:
        conn.close()


# --- Noyau -----------------------------------------------------------------

def test_empreinte_taille_et_journal(conn, tmp_path):
    fichier = tmp_path / "pharmacie-test.db"
    fichier.write_bytes(b"abc" * 1000)

    evenement = sauvegardes.enregistrer_evenement(
        conn, fichier=fichier, succes=True
    )
    assert evenement["succes"] == 1
    assert evenement["fichier"] == "pharmacie-test.db"
    assert evenement["taille_octets"] == 3000
    assert evenement["empreinte"] == hashlib.sha256(fichier.read_bytes()).hexdigest()
    assert evenement["code_erreur"] == ""

    lignes = conn.execute(
        "SELECT details FROM journal WHERE action = 'sauvegarde'"
    ).fetchall()
    assert len(lignes) == 1
    details = lignes[0]["details"]
    assert evenement["empreinte"] in details
    assert "3000 octets" in details
    # Jamais le chemin absolu (il peut contenir le nom de l'utilisateur).
    assert str(tmp_path) not in details
    assert "pharmacie-test.db" in details


def test_echec_ecriture_conserve_le_fichier(tmp_path):
    """Si la trace ne peut pas être écrite, la copie reste sur le disque."""
    fichier = tmp_path / "copie.db"
    fichier.write_bytes(b"copie precieuse")

    # Une base sans la table : l'INSERT échoue, comme un journal indisponible.
    conn = sqlite3.connect(tmp_path / "sans_table.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            sauvegardes.enregistrer_evenement(conn, fichier=fichier, succes=True)
    finally:
        conn.close()
    assert fichier.exists()
    assert fichier.read_bytes() == b"copie precieuse"


def test_code_erreur_ferme_et_echec(conn, tmp_path):
    fichier = tmp_path / "copie.db"
    fichier.write_bytes(b"copie")

    with pytest.raises(sauvegardes.ErreurSauvegarde):
        sauvegardes.enregistrer_evenement(
            conn,
            fichier=fichier,
            succes=False,
            code_erreur="sqlite3.OperationalError: disque plein",
        )

    evenement = sauvegardes.enregistrer_evenement(
        conn, fichier=fichier, succes=False
    )
    assert evenement["succes"] == 0
    assert evenement["code_erreur"] == "sauvegarde_echouee"
    assert evenement["taille_octets"] == 0
    assert evenement["empreinte"] == ""


def test_fichier_absent_est_un_echec(conn, tmp_path):
    evenement = sauvegardes.enregistrer_evenement(
        conn, fichier=tmp_path / "absent.db", succes=True
    )
    assert evenement["succes"] == 0
    assert evenement["code_erreur"] == "sauvegarde_echouee"


# --- Script complet --------------------------------------------------------

def test_script_cree_trace_et_rotation(tmp_path):
    base = tmp_path / "pharmacie.db"
    base_donnees.initialiser_base(base)
    dossier = tmp_path / "sauvegardes"
    dossier.mkdir()
    # 32 anciennes copies : la rotation doit n'en garder que 30 au total.
    for indice in range(32):
        faux = dossier / f"pharmacie-2020-01-{indice + 1:02d}_00-00-00.db"
        faux.write_bytes(b"ancien")
        os.utime(faux, (1_600_000_000 + indice, 1_600_000_000 + indice))

    resultat = _lancer_script(base, dossier)
    assert resultat.returncode == 0, resultat.stderr

    copies = sorted(dossier.glob("pharmacie-*.db"))
    assert len(copies) == 30
    # Les trois plus anciennes ont été retirées, la nouvelle copie est gardée.
    assert not (dossier / "pharmacie-2020-01-01_00-00-00.db").exists()
    assert not (dossier / "pharmacie-2020-01-02_00-00-00.db").exists()
    assert not (dossier / "pharmacie-2020-01-03_00-00-00.db").exists()
    nouvelle = max(copies, key=lambda chemin: chemin.stat().st_mtime)

    conn = base_donnees.connexion(base)
    try:
        evenement = conn.execute("SELECT * FROM evenements_sauvegarde").fetchone()
        assert evenement is not None
        assert evenement["succes"] == 1
        assert evenement["fichier"] == nouvelle.name
        assert evenement["taille_octets"] == nouvelle.stat().st_size
        assert evenement["empreinte"] == hashlib.sha256(
            nouvelle.read_bytes()
        ).hexdigest()
        assert conn.execute(
            "SELECT COUNT(*) FROM journal WHERE action = 'sauvegarde'"
        ).fetchone()[0] == 1
    finally:
        conn.close()


def test_script_echec_copie_trace_l_echec(tmp_path):
    base = tmp_path / "pharmacie.db"
    base_donnees.initialiser_base(base)
    # Un fichier à la place du dossier : la copie ne peut pas être créée.
    dossier = tmp_path / "pas_un_dossier"
    dossier.write_text("ceci est un fichier")

    resultat = _lancer_script(base, dossier)
    assert resultat.returncode == 1
    assert dossier.is_file()

    conn = base_donnees.connexion(base)
    try:
        evenement = conn.execute("SELECT * FROM evenements_sauvegarde").fetchone()
        assert evenement is not None
        assert evenement["succes"] == 0
        assert evenement["code_erreur"] == "sauvegarde_echouee"
        assert evenement["empreinte"] == ""
    finally:
        conn.close()
