"""Accès maintenance local — SA-16 (issue #67).

Couvre l'ouverture par le pharmacien, l'empreinte seule en base, l'expiration,
le refus des ventes, le vendeur sans droit, le motif trop court et l'append-only
du journal.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from serveur.core import acces_maintenance, base_donnees, config, migrations, securite
from serveur.main import app

MOTIF_VALIDE = "Intervention hotline sur la base locale"


@pytest.fixture
def base_test(tmp_path, monkeypatch):
    """Base temporaire partagée par le client et les accès directs sqlite."""
    chemin = tmp_path / "maintenance.db"
    sauvegardes = tmp_path / "sauvegardes"
    sauvegardes.mkdir()
    monkeypatch.setattr(config, "CHEMIN_BASE", chemin)
    monkeypatch.setattr(config, "CHEMIN_SAUVEGARDES", sauvegardes)
    base_donnees.initialiser_base()
    acces_maintenance.reinitialiser_horloge()
    connexion = base_donnees.connexion()
    try:
        securite.creer_utilisateur(
            connexion, "dr.test", "motdepasse123", "pharmacien"
        )
        securite.creer_utilisateur(
            connexion, "vendeur.test", "motdepasse123", "vendeur"
        )
    finally:
        connexion.close()
    return chemin


@pytest.fixture
def client(base_test):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def conn(base_test):
    connexion = base_donnees.connexion()
    try:
        yield connexion
    finally:
        connexion.close()


@pytest.fixture
def pharmacien(conn) -> int:
    ligne = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.test'"
    ).fetchone()
    return int(ligne["id"])


@pytest.fixture
def vendeur(conn) -> int:
    ligne = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'vendeur.test'"
    ).fetchone()
    return int(ligne["id"])


@pytest.fixture
def paracetamol(conn, pharmacien):
    from serveur.core import stock

    return stock.ajouter_medicament(
        conn,
        code="CIP-MAINT-001",
        nom="Paracétamol",
        dosage="500 mg",
        forme="comprimé",
        prix_achat_min=150,
        prix_vente_min=300,
        stock=50,
        seuil_alerte=5,
        utilisateur_id=pharmacien,
    )


def _connecter(client, nom: str) -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes_session(jeton: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {jeton}"}


def _entetes_maintenance(jeton: str) -> dict[str, str]:
    return {"Authorization": f"Maintenance {jeton}"}


# --- Migration -------------------------------------------------------------

def test_migration_v9_vers_v10(tmp_path):
    chemin = tmp_path / "v9.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE IF EXISTS acces_maintenance")
        conn.execute("PRAGMA user_version = 9")
        conn.commit()
        assert migrations.lire_version(conn) == 9
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='acces_maintenance'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
    finally:
        conn.close()


# --- Ouverture et secret ---------------------------------------------------

def test_ouverture_renvoye_jeton_une_fois_et_empreinte_en_base(client, conn):
    jeton_session = _connecter(client, "dr.test")
    reponse = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 30},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert "jeton" in corps
    jeton = corps["jeton"]
    assert len(jeton) >= 32

    empreinte_attendue = hashlib.sha256(jeton.encode("utf-8")).hexdigest()
    ligne = conn.execute(
        "SELECT empreinte_jeton, motif FROM acces_maintenance ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert ligne["empreinte_jeton"] == empreinte_attendue
    assert jeton not in ligne["empreinte_jeton"]

    # Le jeton en clair ne doit pas apparaître dans le fichier sqlite.
    contenu_db = config.CHEMIN_BASE.read_bytes()
    assert jeton.encode("utf-8") not in contenu_db

    journal = conn.execute(
        "SELECT details FROM journal WHERE action = 'ouverture_acces_maintenance'"
    ).fetchall()
    assert len(journal) == 1
    assert jeton not in journal[0]["details"]
    assert MOTIF_VALIDE in journal[0]["details"]

    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(
            "UPDATE journal SET details = 'falsifié' "
            "WHERE action = 'ouverture_acces_maintenance'"
        )
    conn.rollback()


def test_motif_trop_court_422_sans_ligne(client, conn):
    jeton_session = _connecter(client, "dr.test")
    reponse = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": "tropcourt", "duree_minutes": 15},
    )
    assert reponse.status_code == 422
    assert conn.execute("SELECT COUNT(*) AS n FROM acces_maintenance").fetchone()["n"] == 0


def test_vendeur_sans_gerer_acces_403(client, conn, vendeur, pharmacien):
    securite.definir_permissions(conn, vendeur, [])
    jeton_vendeur = _connecter(client, "vendeur.test")
    reponse = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_vendeur),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 15},
    )
    assert reponse.status_code == 403


# --- Expiration et santé maintenance ---------------------------------------

def test_expiration_refuse_sante_maintenance(client, conn):
    debut = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)
    acces_maintenance.fixer_horloge(lambda: debut)

    jeton_session = _connecter(client, "dr.test")
    ouverture = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 5},
    )
    assert ouverture.status_code == 200
    jeton = ouverture.json()["jeton"]

    sante_ok = client.get(
        "/api/maintenance/sante",
        headers=_entetes_maintenance(jeton),
    )
    assert sante_ok.status_code == 200

    acces_maintenance.fixer_horloge(
        lambda: debut + timedelta(minutes=6)
    )
    sante_refusee = client.get(
        "/api/maintenance/sante",
        headers=_entetes_maintenance(jeton),
    )
    assert sante_refusee.status_code == 401

    fermetures = conn.execute(
        "SELECT action FROM journal WHERE action = 'fermeture_acces_maintenance'"
    ).fetchall()
    assert len(fermetures) == 1


# --- Refus des ventes -------------------------------------------------------

def test_jeton_maintenance_refuse_post_ventes(client, paracetamol):
    jeton_session = _connecter(client, "dr.test")
    ouverture = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 30},
    )
    jeton = ouverture.json()["jeton"]

    reponse = client.post(
        "/api/ventes",
        headers=_entetes_maintenance(jeton),
        json={
            "lignes": [{"medicament_id": paracetamol, "quantite": 1}],
            "client_nom": "",
            "client_telephone": "",
            "mode_paiement": "especes",
            "reference_paiement": "",
        },
    )
    assert reponse.status_code in (401, 403)
    assert reponse.status_code != 201


# --- Journal filtré et sauvegarde autorisées --------------------------------

def test_journal_maintenance_liste_blanche_uniquement(client, conn, pharmacien):
    securite.journaliser(
        conn, pharmacien, "identite_officine", "Test visible maintenance"
    )
    securite.journaliser(
        conn, pharmacien, "vente", "Ne doit pas remonter au jeton maintenance"
    )

    jeton_session = _connecter(client, "dr.test")
    ouverture = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 30},
    )
    jeton = ouverture.json()["jeton"]

    reponse = client.get(
        "/api/maintenance/journal",
        headers=_entetes_maintenance(jeton),
    )
    assert reponse.status_code == 200
    actions = {ligne["action"] for ligne in reponse.json()}
    assert "identite_officine" in actions or "ouverture_acces_maintenance" in actions
    assert "vente" not in actions


def test_sauvegarde_declenchee_sous_jeton_maintenance(client):
    jeton_session = _connecter(client, "dr.test")
    ouverture = client.post(
        "/api/maintenance/acces",
        headers=_entetes_session(jeton_session),
        json={"motif": MOTIF_VALIDE, "duree_minutes": 30},
    )
    jeton = ouverture.json()["jeton"]

    reponse = client.post(
        "/api/maintenance/sauvegarde",
        headers=_entetes_maintenance(jeton),
    )
    assert reponse.status_code == 200
    assert reponse.json()["succes"] == 1
