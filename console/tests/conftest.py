"""Équipements communs aux tests de la console (SA-06)."""
import pytest
from fastapi.testclient import TestClient

from console import base_donnees, config
from console.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base console temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(
        config, "CHEMIN_CLE_PRIVEE", tmp_path / "cles" / "console.key"
    )
    monkeypatch.setattr(config, "MODE", "dev")
    monkeypatch.setattr(
        config, "SECRET", "console-secret-de-test-32-caracteres-minimum"
    )
    monkeypatch.setattr(config, "COUT_BCRYPT", 4)
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def conn(client):
    """Une connexion sur la même base temporaire que le client."""
    connexion = base_donnees.connexion()
    yield connexion
    connexion.close()
