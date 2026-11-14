"""Licence locale, sans bloquer la caisse — SA-02 (issue #53).

Couvre le format de clé, l'empreinte SHA-256, l'aperçu, le journal, le refus
sans identité d'officine, les contrôles d'accès et l'absence de tout réseau.
"""
import hashlib
import socket
import sqlite3

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, licence, migrations, officine, securite
from serveur.main import app

CLE_VALIDE = "P360-ABCD-EFGH-JKLM"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_licence.db")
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


def _identite(conn, pharmacien: int) -> dict:
    return officine.enregistrer_officine(
        conn, nom="Pharmacie du Port", ville="Cotonou", utilisateur_id=pharmacien
    )


# --- Noyau -----------------------------------------------------------------

def test_migration_v2_vers_v3(tmp_path):
    """Une base v2 sans table licence_locale passe en v3 ; idempotent ensuite."""
    chemin = tmp_path / "v2.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE licence_locale")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()
        assert migrations.lire_version(conn) == 2
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='licence_locale'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute("SELECT COUNT(*) FROM licence_locale").fetchone()[0] == 0
    finally:
        conn.close()


def test_format_refuse(conn, pharmacien):
    _identite(conn, pharmacien)
    for cle in (
        "P360-ABCD-EFGH-IJKL",   # I et O sont exclus de l'alphabet
        "P360-ABCD-EFGH",
        "P360-ABCD-EFGH-JKLMN",
        "ABC",
        "",
    ):
        with pytest.raises(licence.ErreurLicence):
            licence.enregistrer_licence(conn, cle, utilisateur_id=pharmacien)
    assert conn.execute("SELECT COUNT(*) FROM licence_locale").fetchone()[0] == 0


def test_format_accepte_empreinte_et_apercu(conn, pharmacien):
    _identite(conn, pharmacien)
    # Les minuscules sont acceptées et normalisées en majuscules.
    enregistree = licence.enregistrer_licence(
        conn, CLE_VALIDE.lower(), utilisateur_id=pharmacien
    )
    assert enregistree["statut"] == "en_attente"
    assert enregistree["formule"] == "essai"
    assert enregistree["expire_le"] == ""
    assert enregistree["verifiee_le"] == ""
    assert enregistree["apercu"] == "JKLM"
    assert enregistree["empreinte"] != CLE_VALIDE
    assert enregistree["empreinte"] == hashlib.sha256(
        CLE_VALIDE.encode("utf-8")
    ).hexdigest()
    assert len(enregistree["empreinte"]) == 64


def test_une_seule_ligne_et_journal_sans_cle(conn, pharmacien):
    _identite(conn, pharmacien)
    licence.enregistrer_licence(conn, CLE_VALIDE, utilisateur_id=pharmacien)
    licence.enregistrer_licence(
        conn, "P360-MNPQ-RSTU-VWXY", utilisateur_id=pharmacien
    )
    assert conn.execute("SELECT COUNT(*) FROM licence_locale").fetchone()[0] == 1
    assert licence.lire_licence(conn)["apercu"] == "VWXY"

    lignes = conn.execute(
        "SELECT details FROM journal WHERE action = 'licence_enregistree'"
    ).fetchall()
    assert len(lignes) == 2
    for ligne in lignes:
        assert CLE_VALIDE not in ligne["details"]
        assert "P360-MNPQ-RSTU-VWXY" not in ligne["details"]
    assert "…JKLM" in lignes[0]["details"]
    assert "…VWXY" in lignes[1]["details"]


# --- API -------------------------------------------------------------------

def test_api_licence_sans_jeton_401(client):
    assert client.get("/api/officine/licence").status_code == 401
    assert client.post(
        "/api/officine/licence", json={"cle": CLE_VALIDE}
    ).status_code == 401


def test_api_licence_sans_permission_403(client):
    _creer_compte("vendeur.licence", role="vendeur")
    jeton = _connecter(client, "vendeur.licence")
    assert client.get(
        "/api/officine/licence", headers=_entetes(jeton)
    ).status_code == 403
    assert client.post(
        "/api/officine/licence",
        headers=_entetes(jeton),
        json={"cle": CLE_VALIDE},
    ).status_code == 403


def test_api_licence_sans_identite_409(client):
    _creer_compte("dr.licence")
    jeton = _connecter(client, "dr.licence")
    reponse = client.post(
        "/api/officine/licence",
        headers=_entetes(jeton),
        json={"cle": CLE_VALIDE},
    )
    assert reponse.status_code == 409
    assert "officine" in reponse.json()["detail"].lower()


def test_api_licence_cle_invalide_422(client):
    _creer_compte("dr.licence")
    jeton = _connecter(client, "dr.licence")
    client.put(
        "/api/officine",
        headers=_entetes(jeton),
        json={"nom": "Pharmacie du Port", "ville": "Cotonou"},
    )
    reponse = client.post(
        "/api/officine/licence",
        headers=_entetes(jeton),
        json={"cle": "P360-ABCD-EFGH-IJKL"},
    )
    assert reponse.status_code == 422
    assert "format" in reponse.json()["detail"].lower()


def test_api_licence_aller_retour_et_vente_possible(client):
    _creer_compte("dr.licence")
    jeton = _connecter(client, "dr.licence")
    entetes = _entetes(jeton)
    client.put(
        "/api/officine",
        headers=entetes,
        json={"nom": "Pharmacie du Port", "ville": "Cotonou"},
    )

    avant = client.get("/api/officine/licence", headers=entetes)
    assert avant.status_code == 200
    assert avant.json()["statut"] == "absente"

    creation = client.post(
        "/api/officine/licence", headers=entetes, json={"cle": CLE_VALIDE}
    )
    assert creation.status_code == 200, creation.text
    assert creation.json()["apercu"] == "JKLM"
    assert creation.json()["statut"] == "en_attente"

    lecture = client.get("/api/officine/licence", headers=entetes)
    assert lecture.status_code == 200
    assert lecture.json()["apercu"] == "JKLM"
    assert lecture.json()["statut"] == "en_attente"

    # La caisse continue de fonctionner : aucune vente n'est bloquée.
    article = client.post(
        "/api/medicaments",
        headers=entetes,
        json={
            "code": "CIP-LIC", "nom": "Paracétamol", "dosage": "500 mg",
            "forme": "comprimé", "prix_achat_min": 150,
            "prix_vente_min": 300, "stock": 10, "seuil_alerte": 2,
        },
    )
    assert article.status_code == 201, article.text
    vente = client.post(
        "/api/ventes",
        headers=entetes,
        json={"lignes": [{"medicament_id": article.json()["id"], "quantite": 1}]},
    )
    assert vente.status_code == 201, vente.text


def test_api_cle_absente_du_fichier_sqlite(client):
    _creer_compte("dr.licence")
    jeton = _connecter(client, "dr.licence")
    entetes = _entetes(jeton)
    client.put(
        "/api/officine",
        headers=entetes,
        json={"nom": "Pharmacie du Port", "ville": "Cotonou"},
    )
    client.post(
        "/api/officine/licence", headers=entetes, json={"cle": CLE_VALIDE}
    ).raise_for_status()

    # Force l'écriture du WAL dans le fichier principal avant de le lire.
    conn = sqlite3.connect(str(config.CHEMIN_BASE))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    contenu = config.CHEMIN_BASE.read_bytes()
    wal = config.CHEMIN_BASE.with_name(config.CHEMIN_BASE.name + "-wal")
    if wal.exists():
        contenu += wal.read_bytes()
    assert CLE_VALIDE.encode("utf-8") not in contenu
    assert CLE_VALIDE.lower().encode("utf-8") not in contenu


def test_api_licence_n_ouvre_aucun_socket(client, monkeypatch):
    _creer_compte("dr.licence")
    jeton = _connecter(client, "dr.licence")
    entetes = _entetes(jeton)
    client.put(
        "/api/officine",
        headers=entetes,
        json={"nom": "Pharmacie du Port", "ville": "Cotonou"},
    )

    def refus(*_args, **_kwargs):
        raise AssertionError("La licence locale ne doit ouvrir aucun socket.")

    monkeypatch.setattr(socket, "socket", refus)
    monkeypatch.setattr(socket, "create_connection", refus)
    reponse = client.post(
        "/api/officine/licence", headers=entetes, json={"cle": CLE_VALIDE}
    )
    assert reponse.status_code == 200
