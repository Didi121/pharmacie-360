"""Santé et isolation de la console — SA-06 (issue #57).

La console est un programme séparé : elle démarre sans `pharmacie.db`, ne
charge pas `serveur` et n'ouvre aucun chemin de `serveur/data`.
"""
import sqlite3
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from console import base_donnees, config
from console.main import app

RACINE = Path(__file__).resolve().parents[2]


def test_sante_console_exacte(client):
    reponse = client.get("/api/sante")
    assert reponse.status_code == 200
    assert reponse.json() == {"etat": "ok", "service": "console"}
    # La console ne réutilise pas le profil monnaie / fiscalité de la caisse.
    assert "monnaie" not in reponse.json()
    assert "fiscalite" not in reponse.json()


def test_aucun_chemin_n_ouvre_serveur_data(tmp_path, monkeypatch):
    """Même au démarrage, la console n'ouvre que sa propre base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(config, "MODE", "dev")
    monkeypatch.setattr(
        config, "SECRET", "console-secret-de-test-32-caracteres-minimum"
    )
    appels = []
    vrai_connexion = sqlite3.connect

    def espion(chemin, *args, **kwargs):
        appels.append(str(chemin))
        return vrai_connexion(chemin, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", espion)
    with TestClient(app) as test_client:
        assert test_client.get("/api/sante").status_code == 200
    conn = base_donnees.connexion()
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()

    assert appels
    for chemin in appels:
        normalise = chemin.replace("\\", "/")
        assert "serveur/data" not in normalise
        assert "pharmacie.db" not in normalise
        assert str(tmp_path) in normalise


def test_import_console_ne_charge_pas_serveur():
    """Importer la console ne doit jamais importer le paquet `serveur`."""
    code = (
        "import sys, console.main; "
        "assert 'serveur' not in sys.modules, "
        "sorted(nom for nom in sys.modules if nom.startswith('serveur'))"
    )
    resultat = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(RACINE),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert resultat.returncode == 0, resultat.stderr
