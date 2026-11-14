"""File de remontée hors ligne — SA-05 (issue #56).

Couvre la migration v5 → v6, l'idempotence de la clé, l'empilement d'un
instantané de santé et d'un événement de sauvegarde dans la même transaction,
l'absence d'empilement lors d'une vente, et l'envoi neutralisé quand
``PHARMACIE_CONSOLE_URL`` est vide (aucun socket, aucune ligne supprimée).
"""
import json
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from serveur.core import (
    base_donnees,
    config,
    file_remontee,
    migrations,
    sauvegardes,
    sante,
    securite,
)
from serveur.main import app

RACINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_file.db")
    monkeypatch.setattr(config, "CONSOLE_URL", "")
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


def _ajouter_medicament(client, jeton: str) -> int:
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={
            "code": "CIP-FILE-001",
            "nom": "Paracétamol",
            "dosage": "500 mg",
            "forme": "comprimé",
            "prix_achat_min": 150,
            "prix_vente_min": 300,
            "stock": 50,
            "seuil_alerte": 5,
        },
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["id"]


def _compter(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- Migration -------------------------------------------------------------

def test_migration_v5_vers_v6(tmp_path):
    """Une base v5 sans table file_remontee passe en v6 ; idempotent."""
    chemin = tmp_path / "v5.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE file_remontee")
        conn.execute("PRAGMA user_version = 5")
        conn.commit()
        assert migrations.lire_version(conn) == 5
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='file_remontee'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert _compter(conn, "file_remontee") == 0
    finally:
        conn.close()


# --- Noyau : empilement et idempotence -------------------------------------

def test_empiler_est_idempotent(conn):
    cle = "6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c"
    premier = file_remontee.empiler(
        conn, "sante", {"a": 1}, cle_idempotence=cle
    )
    second = file_remontee.empiler(
        conn, "sauvegarde", {"b": 2}, cle_idempotence=cle.upper()
    )

    assert _compter(conn, "file_remontee") == 1
    assert premier["id"] == second["id"]
    assert second["cle_idempotence"] == cle
    assert second["type"] == "sante"
    charge = json.loads(second["charge_json"])
    assert charge["a"] == 1
    assert charge["type"] == "sante"
    assert charge["cle_idempotence"] == cle


def test_type_et_cle_invalides_refuses(conn):
    with pytest.raises(file_remontee.ErreurFile):
        file_remontee.empiler(conn, "inconnu", {"a": 1})
    with pytest.raises(file_remontee.ErreurFile):
        file_remontee.empiler(
            conn, "sante", {"a": 1}, cle_idempotence="pas-un-uuid"
        )
    with pytest.raises(file_remontee.ErreurFile):
        file_remontee.empiler(conn, "sante", "pas du json")
    assert _compter(conn, "file_remontee") == 0


def test_charge_trop_grosse_est_marquee_et_non_envoyee(conn, monkeypatch):
    monkeypatch.setattr(config, "CONSOLE_URL", "")
    ligne = file_remontee.empiler(
        conn,
        "sante",
        {"remplissage": "x" * (file_remontee.TAILLE_MAX_CHARGE + 1)},
    )

    assert ligne["derniere_erreur_code"] == "charge_trop_grosse"
    assert ligne["envoye_le"] == ""
    assert file_remontee.compter_en_attente(conn) == 0
    assert file_remontee.compter_bloquees(conn) == 1

    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 0
    assert resultat["restantes"] == 0
    assert resultat["bloquees"] == 1
    assert _compter(conn, "file_remontee") == 1


# --- Envoi neutralisé ------------------------------------------------------

def test_envoyer_file_url_vide_sans_reseau(conn, monkeypatch):
    file_remontee.empiler(conn, "sante", {"version_application": "0.3.0"})
    file_remontee.empiler(conn, "sauvegarde", {"succes": 1})
    avant = [dict(ligne) for ligne in conn.execute(
        "SELECT * FROM file_remontee ORDER BY id"
    )]

    def refus(*_args, **_kwargs):
        raise AssertionError(
            "PHARMACIE_CONSOLE_URL vide : aucun socket ne doit être ouvert."
        )

    monkeypatch.setattr(config, "CONSOLE_URL", "")
    monkeypatch.setattr(socket, "socket", refus)
    monkeypatch.setattr(socket, "create_connection", refus)

    resultat = file_remontee.envoyer_file(conn)
    assert resultat == {
        "envoyees": 0,
        "restantes": 2,
        "bloquees": 0,
        "raison": "console_non_configuree",
    }
    apres = [dict(ligne) for ligne in conn.execute(
        "SELECT * FROM file_remontee ORDER BY id"
    )]
    assert apres == avant
    assert all(ligne["envoye_le"] == "" for ligne in apres)
    assert all(ligne["tentatives"] == 0 for ligne in apres)


# --- Empilement depuis la santé et les sauvegardes -------------------------

def test_instantane_sante_empile_une_ligne_technique(conn):
    instantane = sante.enregistrer_instantane(conn)

    assert _compter(conn, "file_remontee") == 1
    ligne = conn.execute("SELECT * FROM file_remontee").fetchone()
    assert ligne["type"] == "sante"
    assert ligne["envoye_le"] == ""
    charge = json.loads(ligne["charge_json"])
    assert charge["version_application"] == instantane["version_application"]
    assert charge["version_schema"] == instantane["version_schema"]
    assert charge["etat"] == "ok"
    assert charge["taille_base_octets"] == instantane["taille_base_octets"]
    assert charge["espace_disque_libre_octets"] == (
        instantane["espace_disque_libre_octets"]
    )
    assert charge["file_attente"] == 0
    assert charge["code_erreur"] == ""
    assert charge["type"] == "sante"
    assert "cle_idempotence" in charge
    for interdit in ("prix", "client", "vente", "patient", "registre"):
        assert all(interdit not in cle.lower() for cle in charge)


def test_instantane_et_file_dans_la_meme_transaction(conn, monkeypatch):
    def echec(*_args, **_kwargs):
        raise RuntimeError("panne simulée de la file")

    monkeypatch.setattr(file_remontee, "empiler_sans_commit", echec)
    with pytest.raises(RuntimeError):
        sante.enregistrer_instantane(conn)

    # La transaction est annulée en entier : ni instantané, ni ligne de file.
    assert _compter(conn, "instantanes_sante") == 0
    assert _compter(conn, "file_remontee") == 0


def test_sauvegarde_empile_sans_chemin_absolu(conn, tmp_path):
    fichier = tmp_path / "pharmacie-test.db"
    fichier.write_bytes(b"abc" * 1000)

    evenement = sauvegardes.enregistrer_evenement(
        conn, fichier=fichier, succes=True
    )

    assert _compter(conn, "file_remontee") == 1
    ligne = conn.execute("SELECT * FROM file_remontee").fetchone()
    assert ligne["type"] == "sauvegarde"
    assert str(tmp_path) not in ligne["charge_json"]
    charge = json.loads(ligne["charge_json"])
    assert charge["fichier"] == "pharmacie-test.db"
    assert charge["succes"] == 1
    assert charge["taille_octets"] == 3000
    assert charge["empreinte"] == evenement["empreinte"]
    assert charge["code_erreur"] == ""
    assert charge["type"] == "sauvegarde"
    assert "cle_idempotence" in charge


# --- La vente n'empile rien ------------------------------------------------

def test_vente_api_n_empile_rien(client):
    _creer_compte("dr.file")
    jeton = _connecter(client, "dr.file")
    medicament_id = _ajouter_medicament(client, jeton)

    conn = base_donnees.connexion()
    try:
        assert _compter(conn, "file_remontee") == 0
    finally:
        conn.close()

    reponse = client.post(
        "/api/ventes",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament_id, "quantite": 2}]},
    )
    assert reponse.status_code == 201, reponse.text

    conn = base_donnees.connexion()
    try:
        assert _compter(conn, "file_remontee") == 0
    finally:
        conn.close()
