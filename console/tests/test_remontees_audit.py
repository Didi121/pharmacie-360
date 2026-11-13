"""Réception des remontées audit — SA-11 (issue #62).

Vérifie que la console stocke les copies filtrées du journal dans
``copies_journal``, refuse les duplicatas et expose une lecture seule.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from console import base_donnees, cles, parc, securite, signature


def _entetes(
    cle_privee: Ed25519PrivateKey,
    *,
    id_public: str,
    corps: bytes,
    horodatage: int | str,
    nonce: str,
) -> dict[str, str]:
    return {
        "X-Officine-Id": id_public,
        "X-Horodatage": str(horodatage),
        "X-Nonce": nonce,
        "X-Signature": signature.signer(
            cle_privee,
            "POST",
            "/api/remontees",
            horodatage,
            nonce,
            corps,
        ),
    }


@pytest.fixture
def officine_signee(client, conn):
    """Une officine de test avec sa clé publique et une licence active."""
    cle_privee = Ed25519PrivateKey.generate()
    id_public = str(uuid.uuid4())
    officine_id = parc.creer_officine(conn, id_public, "Pharmacie Test")
    parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )
    parc.enregistrer_cle_publique(
        conn,
        officine_id,
        cles.encoder_cle_publique(cle_privee.public_key()),
    )
    return {
        "id": officine_id,
        "id_public": id_public,
        "cle_privee": cle_privee,
    }


@pytest.fixture
def operateur(client, conn):
    """Un opérateur console authentifié."""
    securite.creer_operateur(conn, "admin", "motdepasse123")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "admin", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _corps_audit(journal_id: int = 1) -> bytes:
    charge = {
        "type": "audit",
        "cle_idempotence": "6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c",
        "journal_id": journal_id,
        "auteur": "dr.audit",
        "action": "connexion",
        "details": "Connexion OK",
        "cree_le": "2026-11-12 10:00:00",
    }
    return json.dumps(charge, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _corps_mise_a_jour(
    *,
    version: str,
    statut: str,
    code: str,
    cle_idempotence: str,
) -> bytes:
    charge = {
        "type": "mise_a_jour",
        "cle_idempotence": cle_idempotence,
        "version": version,
        "statut": statut,
        "code": code,
    }
    return json.dumps(charge, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def test_audit_ajoute_une_copie(client, officine_signee):
    corps = _corps_audit(1)
    nonce = str(uuid.uuid4())
    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=int(time.time()),
            nonce=nonce,
        ),
    )
    assert reponse.status_code == 200, reponse.text

    conn = base_donnees.connexion()
    try:
        copie = conn.execute("SELECT * FROM copies_journal").fetchone()
        assert copie is not None
        assert copie["journal_id"] == 1
        assert copie["auteur"] == "dr.audit"
        assert copie["action"] == "connexion"
        assert copie["details"] == "Connexion OK"
        assert conn.execute("SELECT COUNT(*) FROM copies_journal").fetchone()[0] == 1
    finally:
        conn.close()


def test_audit_rejeu_idempotent(client, officine_signee):
    corps = _corps_audit(2)
    entetes_1 = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )
    # Même corps, même clé d'idempotence, mais nonce différent = rejeu légitime.
    entetes_2 = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )

    assert client.post("/api/remontees", content=corps, headers=entetes_1).status_code == 200
    assert client.post("/api/remontees", content=corps, headers=entetes_2).status_code == 200

    conn = base_donnees.connexion()
    try:
        assert conn.execute("SELECT COUNT(*) FROM copies_journal").fetchone()[0] == 1
    finally:
        conn.close()


def test_mise_a_jour_reussi_et_rejeu_met_a_jour_deploiement(
    client, officine_signee
):
    corps = _corps_mise_a_jour(
        version="0.99.0",
        statut="reussi",
        code="ok",
        cle_idempotence="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    )
    entetes_1 = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )
    entetes_2 = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )

    assert client.post("/api/remontees", content=corps, headers=entetes_1).status_code == 200
    assert client.post("/api/remontees", content=corps, headers=entetes_2).status_code == 200

    conn = base_donnees.connexion()
    try:
        remontee = conn.execute(
            "SELECT COUNT(*) FROM remontees WHERE type = 'mise_a_jour'"
        ).fetchone()[0]
        deploiements = conn.execute("SELECT * FROM deploiements").fetchall()
        assert remontee == 1
        assert len(deploiements) == 1
        assert deploiements[0]["version"] == "0.99.0"
        assert deploiements[0]["statut"] == "reussi"
        assert deploiements[0]["code"] == "ok"
    finally:
        conn.close()


def test_mise_a_jour_retour_arriere_ne_stocke_pas_exception(
    client, officine_signee
):
    corps = _corps_mise_a_jour(
        version="0.99.0",
        statut="retour_arriere",
        code="sante_echouee",
        cle_idempotence="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    )
    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=int(time.time()),
            nonce=str(uuid.uuid4()),
        ),
    )
    assert reponse.status_code == 200, reponse.text

    conn = base_donnees.connexion()
    try:
        deploiement = conn.execute("SELECT * FROM deploiements").fetchone()
        assert deploiement["statut"] == "retour_arriere"
        assert deploiement["code"] == "sante_echouee"
        assert "Traceback" not in deploiement["code"]
    finally:
        conn.close()


def test_lecture_journal_officine(client, officine_signee, operateur):
    corps = _corps_audit(3)
    id_public = officine_signee["id_public"]
    client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=id_public,
            corps=corps,
            horodatage=int(time.time()),
            nonce=str(uuid.uuid4()),
        ),
    )

    sans_jeton = client.get(f"/api/journal/{id_public}")
    assert sans_jeton.status_code == 401

    avec_jeton = client.get(
        f"/api/journal/{id_public}",
        headers={"Authorization": f"Bearer {operateur}"},
    )
    assert avec_jeton.status_code == 200, avec_jeton.text
    resultat = avec_jeton.json()
    assert len(resultat) == 1
    assert resultat[0]["action"] == "connexion"
