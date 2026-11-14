"""Consentement explicite du pharmacien — SA-18 (issue #69)."""
from __future__ import annotations

import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from console import base_donnees as console_base
from console import cles as console_cles
from console import config as console_config
from console import main as console_main
from console import parc as console_parc
from console import signature as console_signature
from serveur.core import (
    base_donnees,
    cles,
    config,
    consentements,
    file_remontee,
    migrations,
    securite,
)


@pytest.fixture
def console_app(tmp_path, monkeypatch):
    monkeypatch.setattr(console_config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(
        console_config, "CHEMIN_CLE_PRIVEE", tmp_path / "console.key"
    )
    monkeypatch.setattr(console_config, "MODE", "dev")
    monkeypatch.setattr(
        console_config, "SECRET", "console-secret-de-test-32-caracteres-minimum"
    )
    monkeypatch.setattr(console_config, "COUT_BCRYPT", 4)
    with TestClient(console_main.app) as _:
        pass
    return console_main.app


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "pharmacie.db")
    monkeypatch.setattr(config, "CHEMIN_CLE_OFFICINE", tmp_path / "officine.key")
    monkeypatch.setattr(config, "CONSOLE_URL", "http://testconsole")
    base_donnees.initialiser_base()
    connexion = base_donnees.connexion()
    yield connexion
    connexion.close()
    consentements.reinitialiser_horloge()


@pytest.fixture
def client(conn):
    from serveur.main import app

    return TestClient(app)


def _pharmacien_gerant(conn, client):
    securite.creer_utilisateur(conn, "dr.ph", "motdepasse123", "pharmacien")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.ph", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200
    return reponse.json()["jeton"]


def test_migration_consentements_idempotente(tmp_path):
    chemin = tmp_path / "v11.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("DROP TABLE IF EXISTS consentements")
        conn.execute("PRAGMA user_version = 11")
        conn.commit()
        assert migrations.lire_version(conn) == 11
    finally:
        conn.close()

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='consentements'"
        ).fetchone()
        assert migrations.appliquer(conn) == migrations.SCHEMA_VERSION
    finally:
        conn.close()


def test_vente_ne_part_pas_sans_consentement(conn):
    securite.creer_utilisateur(conn, "v", "motdepasse123", "vendeur")
    uid = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'v'"
    ).fetchone()["id"]
    securite.journaliser(conn, uid, "vente", "2 × Paracétamol")
    assert file_remontee.empiler_audit(conn) == 0


def test_ventes_oui_clients_non(conn):
    securite.creer_utilisateur(conn, "dr.ph", "motdepasse123", "pharmacien")
    uid = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.ph'"
    ).fetchone()["id"]
    consentements.accorder(conn, categorie="ventes", duree_jours=7, utilisateur_id=uid)
    securite.journaliser(conn, uid, "vente", "Vente A")
    securite.journaliser(conn, uid, "ajout_client", "Client Dupont")
    file_remontee.empiler_audit(conn)
    actions = {
        json.loads(ligne["charge_json"])["action"]
        for ligne in conn.execute("SELECT charge_json FROM file_remontee")
    }
    assert "vente" in actions
    assert "ajout_client" not in actions


def test_revoque_ne_remonte_plus(conn):
    securite.creer_utilisateur(conn, "dr.ph", "motdepasse123", "pharmacien")
    uid = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.ph'"
    ).fetchone()["id"]
    consentements.accorder(conn, categorie="ventes", duree_jours=7, utilisateur_id=uid)
    securite.journaliser(conn, uid, "vente", "Vente 1")
    file_remontee.empiler_audit(conn)
    consentements.revoquer(conn, categorie="ventes", utilisateur_id=uid)
    file_remontee.empiler_audit(conn)
    securite.journaliser(conn, uid, "vente", "Vente 2")
    file_remontee.empiler_audit(conn)
    details = [
        json.loads(ligne["charge_json"]).get("details", "")
        for ligne in conn.execute(
            "SELECT charge_json FROM file_remontee WHERE type = 'audit'"
        )
    ]
    assert any("Vente 1" in str(d) for d in details)
    assert not any("Vente 2" in str(d) for d in details)


def test_prix_modification_medicament(conn):
    securite.creer_utilisateur(conn, "dr.ph", "motdepasse123", "pharmacien")
    uid = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.ph'"
    ).fetchone()["id"]
    securite.journaliser(
        conn, uid, "modification_medicament", "Modification (prix de vente : 300 → 350)"
    )
    assert file_remontee.empiler_audit(conn) == 0
    consentements.accorder(conn, categorie="prix", duree_jours=3, utilisateur_id=uid)
    file_remontee.empiler_audit(conn)
    actions = {
        json.loads(ligne["charge_json"])["action"]
        for ligne in conn.execute(
            "SELECT charge_json FROM file_remontee WHERE type = 'audit'"
        )
    }
    assert "modification_medicament" in actions


def test_duree_31_jours_refusee(client, conn):
    jeton = _pharmacien_gerant(conn, client)
    reponse = client.post(
        "/api/consentements/accorder",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"categorie": "ventes", "duree_jours": 31},
    )
    assert reponse.status_code == 422


def test_categorie_registre_refusee(client, conn):
    jeton = _pharmacien_gerant(conn, client)
    reponse = client.post(
        "/api/consentements/accorder",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"categorie": "registre", "duree_jours": 7},
    )
    assert reponse.status_code == 422


def _corps_audit(
    journal_id: int, action: str, details: str, cle: str | None = None
) -> bytes:
    charge = {
        "type": "audit",
        "cle_idempotence": cle or str(uuid.uuid4()),
        "journal_id": journal_id,
        "auteur": "dr.ph",
        "action": action,
        "details": details,
        "cree_le": "2026-11-14 10:00:00",
    }
    return json.dumps(charge, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _entetes_remontee(
    cle_privee_officine,
    *,
    id_public: str,
    corps: bytes,
) -> dict[str, str]:
    horodatage = str(int(time.time()))
    nonce = str(uuid.uuid4())
    return {
        "X-Officine-Id": id_public,
        "X-Horodatage": horodatage,
        "X-Nonce": nonce,
        "X-Signature": console_signature.signer(
            cle_privee_officine,
            "POST",
            "/api/remontees",
            horodatage,
            nonce,
            corps,
        ),
    }


def test_console_refuse_vente_sans_consentement(console_app):
    id_public = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    cc = console_base.connexion()
    try:
        officine_id = console_parc.creer_officine(
            cc, id_public, "Pharmacie Test", "Cotonou"
        )
        console_parc.emettre_licence(
            cc, officine_id, formule="essai", expire_le="2099-12-31", operateur="admin"
        )
        console_parc.enregistrer_cle_publique(
            cc, officine_id, cle_publique_officine
        )
    finally:
        cc.close()

    corps = _corps_audit(42, "vente", "Vente interdite")
    reponse = TestClient(console_app).post(
        "/api/remontees",
        content=corps,
        headers=_entetes_remontee(
            cle_privee_officine, id_public=id_public, corps=corps
        ),
    )
    assert reponse.status_code == 403, reponse.text