"""SA-21 — opérateurs console distincts des comptes officine (issue #72)."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from console import config as console_config
from console import securite as console_securite
from serveur.core import base_donnees, config, securite
from serveur.main import app

ROLES_HISTORIQUES = ("pharmacien", "vendeur", "caissier", "assistant")


def test_roles_officine_inchanges():
    """Les rôles de la caisse ne comprennent pas de compte console."""
    assert securite.ROLES == ROLES_HISTORIQUES


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def test_jeton_console_refuse_par_api_officine(client, tmp_path, monkeypatch):
    """Un jeton émis par la console ne peut pas lire l'identité locale."""
    monkeypatch.setattr(
        console_config,
        "SECRET",
        "console-secret-de-test-32-caracteres-minimum",
    )
    operateur = {"id": 1, "nom_utilisateur": "op.test"}
    jeton = console_securite.creer_jeton(operateur)

    reponse = client.get(
        "/api/officine",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert reponse.status_code == 401

    # Même secret : le type « console » et l'absence de `jti` restent refusés.
    secret_partage = "secret-partage-32-caracteres-mini!"
    monkeypatch.setattr(config, "SECRET", secret_partage)
    monkeypatch.setattr(console_config, "SECRET", secret_partage)
    maintenant = datetime.now(timezone.utc)
    jeton_trompeur = jwt.encode(
        {
            "sub": "1",
            "nom_utilisateur": "op.test",
            "type": "console",
            "iat": maintenant,
            "exp": maintenant + timedelta(hours=1),
        },
        secret_partage,
        algorithm="HS256",
    )
    reponse2 = client.get(
        "/api/officine",
        headers={"Authorization": f"Bearer {jeton_trompeur}"},
    )
    assert reponse2.status_code == 401