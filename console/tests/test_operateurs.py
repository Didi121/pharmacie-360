"""Opérateurs de la console — SA-06 (issue #57).

Couvre la création d'un opérateur (bcrypt), le login avec jeton, le 401
uniforme, le refus d'un `CONSOLE_SECRET` trop court en mode prod et le script
d'amorçage.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from console import config, securite
from console.main import app

RACINE = Path(__file__).resolve().parents[2]
SECRET_TEST = "console-secret-de-test-32-caracteres-minimum"


def _creer_operateur(nom="sambo", mot_de_passe="motdepasse123") -> int:
    conn = sqlite3.connect(str(config.CHEMIN_BASE))
    conn.row_factory = sqlite3.Row
    try:
        return securite.creer_operateur(conn, nom, mot_de_passe)
    finally:
        conn.close()


def test_creation_login_et_jeton(client):
    identifiant = _creer_operateur()

    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "Sambo", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["nom_utilisateur"] == "sambo"
    assert corps["jeton"]

    moi = client.get(
        "/api/auth/moi",
        headers={"Authorization": f"Bearer {corps['jeton']}"},
    )
    assert moi.status_code == 200, moi.text
    assert moi.json() == {"id": identifiant, "nom_utilisateur": "sambo"}


def test_mauvais_mot_de_passe_et_compte_inconnu_401_uniforme(client):
    _creer_operateur()

    mauvais = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "sambo", "mot_de_passe": "mauvais"},
    )
    inconnu = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "inconnu", "mot_de_passe": "motdepasse123"},
    )
    assert mauvais.status_code == 401
    assert inconnu.status_code == 401
    assert mauvais.json()["detail"] == inconnu.json()["detail"]
    assert mauvais.json()["detail"] == (
        "Nom d'utilisateur ou mot de passe incorrect."
    )


def test_mot_de_passe_stocke_hache(client, conn):
    _creer_operateur()
    ligne = conn.execute(
        "SELECT mot_de_passe_hash FROM operateurs WHERE nom_utilisateur = 'sambo'"
    ).fetchone()
    assert ligne is not None
    assert ligne["mot_de_passe_hash"] != "motdepasse123"
    assert ligne["mot_de_passe_hash"].startswith("$2")


def test_secret_trop_court_en_mode_prod_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.setattr(config, "SECRET", "court")
    monkeypatch.setenv("CONSOLE_SECRET", "court")

    with pytest.raises(RuntimeError, match="CONSOLE_SECRET"):
        with TestClient(app):
            pass
    assert not (tmp_path / "console.db").exists()


def _env_script(base: Path, *, mode: str = "dev", secret: str = SECRET_TEST) -> dict:
    env = os.environ.copy()
    env.update(
        {
            "CONSOLE_BASE": str(base),
            "CONSOLE_MODE": mode,
            "CONSOLE_SECRET": secret,
            "CONSOLE_COUT_BCRYPT": "4",
            "PYTHONPATH": str(RACINE),
        }
    )
    return env


def test_script_creer_operateur(tmp_path):
    base = tmp_path / "console.db"
    resultat = subprocess.run(
        [
            sys.executable,
            "-m",
            "console.scripts.creer_operateur",
            "Sambo",
            "motdepasse123",
        ],
        cwd=str(RACINE),
        env=_env_script(base),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert resultat.returncode == 0, resultat.stderr

    conn = sqlite3.connect(str(base))
    conn.row_factory = sqlite3.Row
    try:
        ligne = conn.execute("SELECT * FROM operateurs").fetchone()
        assert ligne is not None
        assert ligne["nom_utilisateur"] == "sambo"
        assert ligne["mot_de_passe_hash"].startswith("$2")
        assert ligne["mot_de_passe_hash"] != "motdepasse123"
    finally:
        conn.close()


def _jeton_operateur(client, nom="sambo", mot_de_passe="motdepasse123") -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def test_sa21_creation_second_operateur_et_journal(client, conn):
    """SA-21 : un opérateur connecté peut en créer un autre ; journal append-only."""
    _creer_operateur()
    jeton = _jeton_operateur(client)
    creation = client.post(
        "/api/auth/operateurs",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"nom_utilisateur": "collègue", "mot_de_passe": "motdepasse123"},
    )
    assert creation.status_code == 200, creation.text
    assert creation.json()["nom_utilisateur"] == "collègue"
    assert creation.json()["actif"] is True

    journal = conn.execute(
        "SELECT operateur, action, cible FROM journal_console "
        "WHERE action = 'creation_operateur'"
    ).fetchone()
    assert journal is not None
    assert journal["operateur"] == "sambo"
    assert journal["cible"] == "collègue"

    deuxieme = _jeton_operateur(client, "collègue", "motdepasse123")
    assert client.get(
        "/api/auth/moi",
        headers={"Authorization": f"Bearer {deuxieme}"},
    ).status_code == 200


def test_sa21_desactivation_et_401_apres_jeton(client, conn):
    """SA-21 : l'opérateur désactivé ne se connecte plus avec son ancien jeton."""
    admin_id = _creer_operateur()
    coll_id = securite.creer_operateur(conn, "collègue", "motdepasse123")
    jeton_admin = _jeton_operateur(client)
    jeton_coll = _jeton_operateur(client, "collègue", "motdepasse123")

    desactive = client.post(
        f"/api/auth/operateurs/{coll_id}/desactivation",
        headers={"Authorization": f"Bearer {jeton_admin}"},
    )
    assert desactive.status_code == 200, desactive.text
    assert desactive.json()["actif"] is False

    journal = conn.execute(
        "SELECT operateur, action, cible FROM journal_console "
        "WHERE action = 'desactivation_operateur'"
    ).fetchone()
    assert journal is not None
    assert journal["operateur"] == "sambo"
    assert journal["cible"] == "collègue"

    assert client.get(
        "/api/auth/moi",
        headers={"Authorization": f"Bearer {jeton_coll}"},
    ).status_code == 401

    connexion = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "collègue", "mot_de_passe": "motdepasse123"},
    )
    assert connexion.status_code == 401
    _ = admin_id  # amorçage documenté


def test_sa21_dernier_operateur_actif_protege(client, conn):
    """SA-21 : impossible de désactiver le seul opérateur actif."""
    admin_id = _creer_operateur()
    jeton = _jeton_operateur(client)
    refus = client.post(
        f"/api/auth/operateurs/{admin_id}/desactivation",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert refus.status_code == 400
    assert "dernier opérateur actif" in refus.json()["detail"]
    assert conn.execute(
        "SELECT actif FROM operateurs WHERE id = ?", (admin_id,)
    ).fetchone()[0] == 1


def test_sa21_routes_operateurs_exigent_jeton(client):
    """SA-21 : création et désactivation refusées sans jeton."""
    assert client.post(
        "/api/auth/operateurs",
        json={"nom_utilisateur": "x", "mot_de_passe": "motdepasse123"},
    ).status_code == 401
    assert client.post("/api/auth/operateurs/1/desactivation").status_code == 401


def test_script_refuse_secret_court_en_mode_prod(tmp_path):
    base = tmp_path / "console.db"
    resultat = subprocess.run(
        [
            sys.executable,
            "-m",
            "console.scripts.creer_operateur",
            "sambo",
            "motdepasse123",
        ],
        cwd=str(RACINE),
        env=_env_script(base, mode="prod", secret="court"),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert resultat.returncode == 1
    assert "CONSOLE_SECRET" in (resultat.stdout + resultat.stderr)
    assert not base.exists()
