"""Suspension et rétablissement d'une licence — SA-20 (issue #71).

Le Super admin suspend une officine avec un motif obligatoire. La console
journalise le geste et annonce l'état dans la prochaine réponse signée. Une
suspension ne touche jamais les autres officines.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from console import cles, parc, securite, signature


def _operateur(client, conn) -> str:
    securite.creer_operateur(conn, "admin", "motdepasse123")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "admin", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes_operateur(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _officine(
    conn: sqlite3.Connection,
    *,
    id_public: str,
    nom: str,
    expire_le: str = "2099-12-31",
) -> tuple[int, str]:
    officine_id = parc.creer_officine(conn, id_public, nom, "Cotonou")
    _, cle = parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le=expire_le,
        operateur="admin",
    )
    return officine_id, cle


def _statut(conn: sqlite3.Connection, officine_id: int) -> str:
    return conn.execute(
        "SELECT statut FROM licences WHERE officine_id = ? ORDER BY id DESC LIMIT 1",
        (officine_id,),
    ).fetchone()["statut"]


def _journal(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT operateur, action, cible, details FROM journal_console "
        "WHERE action LIKE 'licence_%' ORDER BY id"
    ).fetchall()


def test_suspendre_exige_un_jeton(client, conn):
    officine_id, _ = _officine(
        conn,
        id_public="11111111-1111-4111-8111-111111111111",
        nom="Pharmacie A",
    )
    reponse = client.post(
        "/api/officines/11111111-1111-4111-8111-111111111111"
        "/licence/suspendre",
        json={"motif": "Impayé"},
    )
    assert reponse.status_code == 401
    assert _statut(conn, officine_id) == "active"


def test_suspendre_exige_un_motif(client, conn):
    jeton = _operateur(client, conn)
    _officine(
        conn,
        id_public="22222222-2222-4222-8222-222222222222",
        nom="Pharmacie B",
    )
    for motif in ("", "   "):
        reponse = client.post(
            "/api/officines/22222222-2222-4222-8222-222222222222/licence/suspendre",
            headers=_entetes_operateur(jeton),
            json={"motif": motif},
        )
        assert reponse.status_code == 400, reponse.text
        assert "motif" in reponse.json()["detail"].lower()


def test_suspendre_puis_retablir_journalise_et_isole_les_officines(client, conn):
    jeton = _operateur(client, conn)
    a_id, _ = _officine(
        conn,
        id_public="33333333-3333-4333-8333-333333333333",
        nom="Pharmacie A",
    )
    b_id, _ = _officine(
        conn,
        id_public="44444444-4444-4444-8444-444444444444",
        nom="Pharmacie B",
    )

    suspendue = client.post(
        "/api/officines/33333333-3333-4333-8333-333333333333/licence/suspendre",
        headers=_entetes_operateur(jeton),
        json={"motif": "Impayé du mois"},
    )
    assert suspendue.status_code == 200, suspendue.text
    assert suspendue.json()["licence"]["statut"] == "suspendue"
    assert _statut(conn, a_id) == "suspendue"
    assert _statut(conn, b_id) == "active"

    journal = _journal(conn)
    assert journal[-1]["action"] == "licence_suspendue"
    assert journal[-1]["operateur"] == "admin"
    assert "Impayé du mois" in journal[-1]["details"]
    assert journal[-1]["cible"] == "33333333-3333-4333-8333-333333333333"

    retablie = client.post(
        "/api/officines/33333333-3333-4333-8333-333333333333/licence/retablir",
        headers=_entetes_operateur(jeton),
        json={"motif": "Paiement reçu"},
    )
    assert retablie.status_code == 200, retablie.text
    assert retablie.json()["licence"]["statut"] == "active"
    assert _statut(conn, a_id) == "active"
    assert _statut(conn, b_id) == "active"

    journal = _journal(conn)
    assert journal[-1]["action"] == "licence_retablie"
    assert journal[-1]["operateur"] == "admin"
    assert "Paiement reçu" in journal[-1]["details"]


def _corps_sante() -> bytes:
    charge = {
        "type": "sante",
        "cle_idempotence": str(uuid.uuid4()),
        "etat": "ok",
    }
    return json.dumps(charge, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _entetes_signes(
    cle_privee: Ed25519PrivateKey,
    *,
    id_public: str,
    corps: bytes,
) -> dict[str, str]:
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())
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


def _officine_signee(conn: sqlite3.Connection, id_public: str) -> Ed25519PrivateKey:
    officine_id = parc.creer_officine(conn, id_public, "Pharmacie Signée", "Cotonou")
    parc.emettre_licence(
        conn,
        officine_id,
        formule="annuelle",
        expire_le="2099-12-31",
        operateur="admin",
    )
    cle_privee = Ed25519PrivateKey.generate()
    parc.enregistrer_cle_publique(
        conn, officine_id, cles.encoder_cle_publique(cle_privee.public_key())
    )
    return cle_privee


def test_la_reponse_signee_annonce_la_suspension_puis_le_retour(client, conn):
    jeton = _operateur(client, conn)
    id_public = "55555555-5555-4555-8555-555555555555"
    cle_privee = _officine_signee(conn, id_public)

    corps = _corps_sante()
    premiere = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes_signes(cle_privee, id_public=id_public, corps=corps),
    )
    assert premiere.status_code == 200, premiere.text
    assert premiere.json()["licence"]["statut"] == "active"

    suspension = client.post(
        f"/api/officines/{id_public}/licence/suspendre",
        headers=_entetes_operateur(jeton),
        json={"motif": "Maintenance de compte"},
    )
    assert suspension.status_code == 200, suspension.text

    corps = _corps_sante()
    pendant = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes_signes(cle_privee, id_public=id_public, corps=corps),
    )
    assert pendant.status_code == 200, pendant.text
    assert pendant.json()["licence"]["statut"] == "suspendue"

    retablissement = client.post(
        f"/api/officines/{id_public}/licence/retablir",
        headers=_entetes_operateur(jeton),
        json={"motif": "Compte régularisé"},
    )
    assert retablissement.status_code == 200, retablissement.text

    corps = _corps_sante()
    apres = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes_signes(cle_privee, id_public=id_public, corps=corps),
    )
    assert apres.status_code == 200, apres.text
    assert apres.json()["licence"]["statut"] == "active"


def test_une_suspension_ne_change_pas_la_licence_dune_autre_officine(
    client, conn
):
    jeton = _operateur(client, conn)
    a_id, _ = _officine(
        conn,
        id_public="66666666-6666-4666-8666-666666666666",
        nom="Pharmacie A",
    )
    b_id, _ = _officine(
        conn,
        id_public="77777777-7777-4777-8777-777777777777",
        nom="Pharmacie B",
    )

    client.post(
        "/api/officines/66666666-6666-4666-8666-666666666666/licence/suspendre",
        headers=_entetes_operateur(jeton),
        json={"motif": "Suspension A"},
    )

    assert _statut(conn, a_id) == "suspendue"
    assert _statut(conn, b_id) == "active"
