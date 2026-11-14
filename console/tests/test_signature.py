"""Authentification mutuelle officine → console — SA-08 (issue #59).

Le vecteur figé ci-dessous est la référence que SA-09 devra reproduire :
même clé de test, même corps, même horodatage, même nonce, même signature.
Aucune clé privée réelle n'est versionnée.
"""
from __future__ import annotations

import sqlite3
import stat
import time
import uuid
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from console import base_donnees, cles, config, nonces, parc, signature

RACINE = Path(__file__).resolve().parents[2]

# Graine factice de 32 octets, réservée au vecteur de test. Elle n'est jamais
# utilisée par la console en fonctionnement.
GRAINE_VECTEUR = b"pharmacie-360-sa08-vecteur-test!"
CORPS_SANTE = b'{"type":"sante","cle_idempotence":"6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c","charge":{}}'
CORPS_VECTEUR = b'{"type":"sante","charge":{}}'
NONCE_VECTEUR = "6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c"
HORODATAGE_VECTEUR = 1700000000
CHAINE_VECTEUR = (
    b"POST\n"
    b"/api/remontees\n"
    b"1700000000\n"
    b"6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c\n"
    b"20d3529b7457986a9a22142cd103667cd003590cf7dc942ac45fd55ff11aa5f6"
)
SIGNATURE_VECTEUR = (
    "sLqmIC7zkOOD/MPfAhWst/UDaq7RWP8kNEv2RxOeJgrSwqmfB+Knxb523nsiqptqpPTNv"
    "IULyH6/OWcvxYfcCA=="
)
CLE_PUBLIQUE_VECTEUR = "hE6NXLfz4972kc0e8Se4h22QhxRrvu9X4nN1yI4ua7c="


def _cle_vecteur() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(GRAINE_VECTEUR)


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
    """Une officine de test avec sa clé publique Ed25519 et une licence active."""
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


def test_vecteur_canonique_fige():
    """Les cinq lignes, octet pour octet, sans espace ni fin de ligne ajoutée."""
    assert (
        signature.chaine_canonique(
            "POST",
            "/api/remontees",
            HORODATAGE_VECTEUR,
            NONCE_VECTEUR,
            CORPS_VECTEUR,
        )
        == CHAINE_VECTEUR
    )


def test_vecteur_signature_ed25519_fige():
    """La signature attendue est figée pour que SA-09 produise les mêmes octets."""
    cle_privee = _cle_vecteur()
    assert (
        signature.signer(
            cle_privee,
            "POST",
            "/api/remontees",
            HORODATAGE_VECTEUR,
            NONCE_VECTEUR,
            CORPS_VECTEUR,
        )
        == SIGNATURE_VECTEUR
    )
    assert (
        cles.encoder_cle_publique(cle_privee.public_key())
        == CLE_PUBLIQUE_VECTEUR
    )
    assert signature.verifier(
        cle_privee.public_key(),
        SIGNATURE_VECTEUR,
        "POST",
        "/api/remontees",
        HORODATAGE_VECTEUR,
        NONCE_VECTEUR,
        CORPS_VECTEUR,
    )


def test_fenetre_horloge_de_cinq_minutes():
    reference = 1_700_000_000
    assert signature.horodatage_acceptable(reference, maintenant=reference + 300)
    assert signature.horodatage_acceptable(reference + 300, maintenant=reference)
    assert not signature.horodatage_acceptable(
        reference, maintenant=reference + 301
    )
    assert not signature.horodatage_acceptable(
        reference + 301, maintenant=reference
    )


def test_requete_bien_signee_200_et_reponse_verifiable(client, officine_signee):
    corps = CORPS_SANTE
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())

    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=horodatage,
            nonce=nonce,
        ),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["recu"] is True
    assert "cle_idempotence" in corps
    signature_reponse = reponse.headers.get("X-Signature-Console")
    assert signature_reponse
    assert signature.verifier(
        cles.cle_publique(),
        signature_reponse,
        "POST",
        "/api/remontees",
        horodatage,
        nonce,
        reponse.content,
    )


def test_un_octet_modifie_dans_le_corps_est_refuse(client, officine_signee):
    corps = CORPS_SANTE
    corps_modifie = corps[:-1] + b"x"
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())
    entetes = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=horodatage,
        nonce=nonce,
    )

    refuse = client.post("/api/remontees", content=corps_modifie, headers=entetes)
    assert refuse.status_code == 401

    # La signature refusée ne doit pas avoir consommé le nonce.
    accepte = client.post("/api/remontees", content=corps, headers=entetes)
    assert accepte.status_code == 200, accepte.text
    assert accepte.json()["recu"] is True


def test_nonce_rejoue_est_refuse(client, officine_signee):
    corps = CORPS_SANTE
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())
    entetes = _entetes(
        officine_signee["cle_privee"],
        id_public=officine_signee["id_public"],
        corps=corps,
        horodatage=horodatage,
        nonce=nonce,
    )

    premiere = client.post("/api/remontees", content=corps, headers=entetes)
    assert premiere.status_code == 200, premiere.text
    assert premiere.json()["recu"] is True
    rejoue = client.post("/api/remontees", content=corps, headers=entetes)
    assert rejoue.status_code == 401
    assert rejoue.json()["detail"] == signature.MESSAGE_401


def test_horodatage_a_plus_de_dix_minutes_est_refuse(client, officine_signee):
    corps = CORPS_SANTE
    horodatage = int(time.time()) + 600
    nonce = str(uuid.uuid4())

    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=horodatage,
            nonce=nonce,
        ),
    )

    assert reponse.status_code == 401
    assert reponse.json()["detail"] == signature.MESSAGE_401


def test_horodatage_trop_ancien_est_refuse(client, officine_signee):
    corps = CORPS_SANTE
    horodatage = int(time.time()) - 600
    nonce = str(uuid.uuid4())

    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            officine_signee["cle_privee"],
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=horodatage,
            nonce=nonce,
        ),
    )

    assert reponse.status_code == 401


def test_mauvaise_cle_est_refusee(client, officine_signee):
    corps = CORPS_SANTE
    autre_cle = Ed25519PrivateKey.generate()
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())

    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            autre_cle,
            id_public=officine_signee["id_public"],
            corps=corps,
            horodatage=horodatage,
            nonce=nonce,
        ),
    )

    assert reponse.status_code == 401
    assert reponse.json()["detail"] == signature.MESSAGE_401


def test_officine_sans_cle_publique_est_refusee(client, conn):
    id_public = str(uuid.uuid4())
    parc.creer_officine(conn, id_public, "Pharmacie Sans Clé")
    corps = CORPS_SANTE
    horodatage = int(time.time())
    nonce = str(uuid.uuid4())

    reponse = client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes(
            Ed25519PrivateKey.generate(),
            id_public=id_public,
            corps=corps,
            horodatage=horodatage,
            nonce=nonce,
        ),
    )

    assert reponse.status_code == 401


def test_cle_publique_epinglee_ne_peut_pas_etre_remplacee(client, conn):
    officine_id = parc.creer_officine(
        conn, str(uuid.uuid4()), "Pharmacie Épinglée"
    )
    premiere = Ed25519PrivateKey.generate().public_key()
    seconde = Ed25519PrivateKey.generate().public_key()
    parc.enregistrer_cle_publique(
        conn, officine_id, cles.encoder_cle_publique(premiere)
    )

    # La même clé est idempotente.
    parc.enregistrer_cle_publique(
        conn, officine_id, cles.encoder_cle_publique(premiere)
    )

    with pytest.raises(parc.ErreurParc, match="déjà épinglée"):
        parc.enregistrer_cle_publique(
            conn, officine_id, cles.encoder_cle_publique(seconde)
        )


def test_cle_privee_console_creee_en_0600_dans_un_dossier_0700(client):
    chemin = config.CHEMIN_CLE_PRIVEE
    assert not chemin.exists()

    cle = cles.charger_ou_creer_cle_privee()
    assert chemin.exists()
    assert len(chemin.read_bytes()) == 32  # jamais la clé privée dans git
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o600
    assert stat.S_IMODE(chemin.parent.stat().st_mode) == 0o700

    # Une deuxième lecture ne régénère pas la clé.
    assert cles.charger_ou_creer_cle_privee().public_key().public_bytes_raw() == (
        cle.public_key().public_bytes_raw()
    )


def test_nonce_oublie_apres_24_heures(conn):
    officine_id = parc.creer_officine(conn, str(uuid.uuid4()), "Pharmacie Nonce")
    nonce = str(uuid.uuid4())
    maintenant = 1_700_000_000

    with base_donnees.transaction(conn):
        assert nonces.enregistrer(conn, officine_id, nonce, maintenant) is True
        assert nonces.enregistrer(conn, officine_id, nonce, maintenant) is False

    assert conn.execute("SELECT COUNT(*) FROM nonces").fetchone()[0] == 1
    with base_donnees.transaction(conn):
        assert nonces.purger(conn, maintenant + 24 * 3600 + 1) == 1
    assert conn.execute("SELECT COUNT(*) FROM nonces").fetchone()[0] == 0


def test_migration_v2_vers_v4_ajoute_colonne_nonces_et_ville(tmp_path):
    chemin = tmp_path / "console-v2.db"
    conn = sqlite3.connect(str(chemin))
    try:
        conn.executescript(
            """
            CREATE TABLE officines (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                id_public TEXT NOT NULL UNIQUE,
                nom       TEXT NOT NULL,
                cree_le   TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO officines (id_public, nom)
            VALUES ('11111111-1111-4111-8111-111111111111', 'Déjà là');
            PRAGMA user_version = 2;
            """
        )
        conn.commit()
    finally:
        conn.close()

    base_donnees.initialiser_base(chemin)

    conn = base_donnees.connexion(chemin)
    try:
        assert base_donnees.lire_version(conn) == 10
        colonnes = {
            ligne["name"]
            for ligne in conn.execute("PRAGMA table_info(officines)").fetchall()
        }
        assert "cle_publique" in colonnes
        assert "ville" in colonnes
        assert (
            conn.execute("SELECT cle_publique FROM officines").fetchone()[0] == ""
        )
        assert conn.execute("SELECT ville FROM officines").fetchone()[0] == ""
        tables = {
            ligne["name"]
            for ligne in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "nonces" in tables
        assert "remontees" in tables
        assert "copies_journal" in tables
        assert "paquets" in tables
        assert "deploiements" in tables
    finally:
        conn.close()


def test_requirements_racine_et_console_ont_cryptography():
    racine = (RACINE / "requirements.txt").read_text(encoding="utf-8").lower()
    console = (RACINE / "console" / "requirements.txt").read_text(
        encoding="utf-8"
    ).lower()
    assert "cryptography" in racine
    assert "cryptography" in console
