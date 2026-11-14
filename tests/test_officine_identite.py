"""Identité locale de l'officine — SA-01 (issue #52).

Couvre la migration v1 → v2, l'unicité de la ligne, la stabilité de
l'identifiant public, le journal d'audit et les contrôles d'accès de l'API.
"""
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, migrations, officine, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_officine.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _creer_compte(nom: str, role: str = "pharmacien") -> None:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()


def _connecter(client, nom: str) -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


# --- Migration et noyau ----------------------------------------------------

def test_migration_v1_vers_v2(tmp_path):
    """Une base v1 sans table officine passe en v2 ; un second appel ne fait rien."""
    chemin = tmp_path / "v1.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE officine")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
        assert migrations.lire_version(conn) == 1
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='officine'"
        ).fetchone()
        # Idempotent : une deuxième application ne change rien.
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute("SELECT COUNT(*) FROM officine").fetchone()[0] == 0
    finally:
        conn.close()


def test_deux_enregistrements_une_seule_ligne(conn, pharmacien):
    """Enregistrer deux fois met à jour la même ligne, sans changer l'UUID."""
    premier = officine.enregistrer_officine(
        conn, nom="Pharmacie du Port", ville="Cotonou", utilisateur_id=pharmacien
    )
    second = officine.enregistrer_officine(
        conn, nom="Pharmacie du Port (nouveau nom)", ville="Porto-Novo",
        utilisateur_id=pharmacien,
    )
    assert conn.execute("SELECT COUNT(*) FROM officine").fetchone()[0] == 1
    assert second["id"] == 1
    assert second["id_public"] == premier["id_public"]
    assert uuid.UUID(second["id_public"])
    assert second["nom"] == "Pharmacie du Port (nouveau nom)"
    assert second["ville"] == "Porto-Novo"


def test_pays_par_defaut_et_validation(conn, pharmacien):
    enregistree = officine.enregistrer_officine(
        conn, nom="Pharmacie Centrale", ville="Parakou", utilisateur_id=pharmacien
    )
    assert enregistree["pays"] == "Bénin"
    with pytest.raises(officine.ErreurOfficine):
        officine.enregistrer_officine(
            conn, nom="   ", ville="Cotonou", utilisateur_id=pharmacien
        )
    with pytest.raises(officine.ErreurOfficine):
        officine.enregistrer_officine(
            conn, nom="Pharmacie", ville="  ", utilisateur_id=pharmacien
        )


def test_journal_identite_officine(conn, pharmacien):
    officine.enregistrer_officine(
        conn, nom="Pharmacie du Port", ville="Cotonou", utilisateur_id=pharmacien
    )
    lignes = conn.execute(
        "SELECT utilisateur_nom, details FROM journal WHERE action = 'identite_officine'"
    ).fetchall()
    assert len(lignes) == 1
    assert lignes[0]["utilisateur_nom"] == "dr.test"
    assert "Pharmacie du Port" in lignes[0]["details"]
    assert "Cotonou" in lignes[0]["details"]
    # Le journal reste append-only : un UPDATE est toujours refusé.
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE journal SET details = 'falsifié' WHERE action = 'identite_officine'")
    conn.rollback()


# --- API -------------------------------------------------------------------

def test_api_officine_sans_jeton_401(client):
    assert client.get("/api/officine").status_code == 401
    assert client.put(
        "/api/officine", json={"nom": "X", "ville": "Y"}
    ).status_code == 401


def test_api_officine_sans_permission_403(client):
    _creer_compte("vendeur.officine", role="vendeur")
    jeton = _connecter(client, "vendeur.officine")
    assert client.get(
        "/api/officine", headers=_entetes(jeton)
    ).status_code == 403
    assert client.put(
        "/api/officine",
        headers=_entetes(jeton),
        json={"nom": "X", "ville": "Y"},
    ).status_code == 403


def test_api_officine_aller_retour(client):
    _creer_compte("dr.officine")
    jeton = _connecter(client, "dr.officine")
    entetes = _entetes(jeton)

    avant = client.get("/api/officine", headers=entetes)
    assert avant.status_code == 200
    assert avant.json()["id_public"] is None
    assert avant.json()["pays"] == "Bénin"

    creation = client.put(
        "/api/officine",
        headers=entetes,
        json={"nom": "Pharmacie du Port", "ville": "Cotonou"},
    )
    assert creation.status_code == 200, creation.text
    identifiant_public = creation.json()["id_public"]
    assert uuid.UUID(identifiant_public)

    modification = client.put(
        "/api/officine",
        headers=entetes,
        json={"nom": "Pharmacie du Port II", "ville": "Cotonou", "pays": "Bénin"},
    )
    assert modification.status_code == 200
    assert modification.json()["id_public"] == identifiant_public

    lecture = client.get("/api/officine", headers=entetes)
    assert lecture.status_code == 200
    assert lecture.json()["nom"] == "Pharmacie du Port II"
    assert lecture.json()["id_public"] == identifiant_public
