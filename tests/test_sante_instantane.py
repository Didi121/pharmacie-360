"""Instantané de santé — SA-03 (issue #54).

Couvre le fichier VERSION, la migration v3 → v4, les mesures techniques, le
plafond de 48 lignes, la liste fermée des codes d'erreur, l'absence de réseau
et l'égalité des routes publiques.
"""
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, migrations, sante, securite
from serveur.main import app

RACINE = Path(__file__).resolve().parents[1]
CLES_INTERDITES = ("prix", "client", "vente", "patient", "registre")


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_sante.db")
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


def _aucune_cle_interdite(charge: dict) -> None:
    for cle in charge:
        for interdit in CLES_INTERDITES:
            assert interdit not in cle.lower(), f"clé interdite : {cle}"


# --- Version et migration --------------------------------------------------

def test_fichier_version_et_application():
    assert (RACINE / "VERSION").read_text(encoding="utf-8").strip() == "0.3.0"
    assert app.version == "0.3.0"
    assert sante.version_application() == "0.3.0"


def test_migration_v3_vers_v4(tmp_path):
    """Une base v3 sans table instantanes_sante passe en v4 ; idempotent."""
    chemin = tmp_path / "v3.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE instantanes_sante")
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
        assert migrations.lire_version(conn) == 3
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='instantanes_sante'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT COUNT(*) FROM instantanes_sante"
        ).fetchone()[0] == 0
    finally:
        conn.close()


# --- Mesure et enregistrement ----------------------------------------------

def test_instantane_mesure_sans_reseau(conn, monkeypatch):
    def refus(*_args, **_kwargs):
        raise AssertionError("La santé locale ne doit ouvrir aucun socket.")

    monkeypatch.setattr(socket, "socket", refus)
    monkeypatch.setattr(socket, "create_connection", refus)

    instantane = sante.enregistrer_instantane(conn)
    assert instantane["version_application"] == "0.3.0"
    assert instantane["version_schema"] == migrations.SCHEMA_VERSION
    assert instantane["etat"] == "ok"
    assert isinstance(instantane["taille_base_octets"], int)
    assert isinstance(instantane["espace_disque_libre_octets"], int)
    assert instantane["taille_base_octets"] >= 0
    assert instantane["espace_disque_libre_octets"] >= 0
    assert instantane["file_attente"] == 0
    assert instantane["code_erreur"] == ""
    _aucune_cle_interdite(instantane)

    ligne = conn.execute("SELECT * FROM instantanes_sante").fetchone()
    assert ligne is not None
    assert ligne["version_application"] == "0.3.0"
    assert ligne["taille_base_octets"] == instantane["taille_base_octets"]


def test_plafond_48_lignes(conn):
    for _ in range(60):
        sante.enregistrer_instantane(conn)
    assert conn.execute("SELECT COUNT(*) FROM instantanes_sante").fetchone()[0] == 48
    plus_ancien = conn.execute(
        "SELECT MIN(id) FROM instantanes_sante"
    ).fetchone()[0]
    # Les 60 premiers identifiants sont 1..60 ; seuls les 48 derniers restent.
    assert plus_ancien == 13


def test_code_erreur_liste_fermee(conn):
    sante.enregistrer_instantane(conn, code_erreur="sauvegarde_echouee")
    assert conn.execute("SELECT COUNT(*) FROM instantanes_sante").fetchone()[0] == 1

    with pytest.raises(sante.ErreurSante):
        sante.enregistrer_instantane(
            conn, code_erreur="sqlite3.OperationalError: table clients absente"
        )
    # La validation a lieu avant toute écriture.
    assert conn.execute("SELECT COUNT(*) FROM instantanes_sante").fetchone()[0] == 1

    with pytest.raises(sante.ErreurSante):
        sante.enregistrer_instantane(conn, file_attente=-1)


# --- API -------------------------------------------------------------------

def test_api_sante_officine_sans_jeton_401(client):
    assert client.get("/api/officine/sante").status_code == 401


def test_api_sante_officine_sans_permission_403(client):
    _creer_compte("vendeur.sante", role="vendeur")
    jeton = _connecter(client, "vendeur.sante")
    assert client.get(
        "/api/officine/sante", headers=_entetes(jeton)
    ).status_code == 403


def test_api_sante_officine_reponse_technique(client):
    _creer_compte("dr.sante")
    jeton = _connecter(client, "dr.sante")
    reponse = client.get("/api/officine/sante", headers=_entetes(jeton))
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()

    for cle in (
        "version_application",
        "version_schema",
        "taille_base_octets",
        "espace_disque_libre_octets",
    ):
        assert cle in corps
    assert corps["version_application"] == "0.3.0"
    assert corps["version_schema"] == migrations.SCHEMA_VERSION
    for cle in ("version_schema", "taille_base_octets", "espace_disque_libre_octets"):
        assert isinstance(corps[cle], int)
        assert corps[cle] >= 0
    _aucune_cle_interdite(corps)

    # La lecture authentifiée a bien enregistré un instantané.
    conn = base_donnees.connexion()
    try:
        assert conn.execute(
            "SELECT COUNT(*) FROM instantanes_sante"
        ).fetchone()[0] == 1
    finally:
        conn.close()


def test_routes_publiques_inchangees(client):
    publique = client.get("/api/sante")
    assert publique.status_code == 200
    assert set(publique.json()) == {"etat", "monnaie", "fiscalite"}

    alias = client.get("/health")
    assert alias.status_code == 200
    assert set(alias.json()) == {"etat", "monnaie"}
