"""Publication et téléchargement des paquets de mise à jour — SA-13 (issue #64).

Le Super admin publie une archive signée. Une archive modifiée est refusée.
L'officine activée et licenciée télécharge le paquet ; un paquet retiré est
inaccessible.
"""
from __future__ import annotations

import base64
import json
import sqlite3
import tarfile
import time
import uuid
from io import BytesIO
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from console import base_donnees, cles, config, paquets as paquets_module, parc, securite, signature


def _racine_code(tmp_path: Path, version: str = "0.99.0", schema: int = 99) -> Path:
    """Crée un arbre de code factice pour construire un paquet."""
    racine = tmp_path / "code"
    racine.mkdir()
    (racine / "VERSION").write_text(version + "\n", encoding="utf-8")
    core = racine / "serveur" / "core"
    core.mkdir(parents=True)
    (core / "migrations.py").write_text(
        f"SCHEMA_VERSION = {schema}\n", encoding="utf-8"
    )
    (racine / "README.md").write_text("# Code\n", encoding="utf-8")
    # Fichiers qui doivent être exclus.
    (racine / ".git").mkdir()
    (racine / ".git" / "config").write_text("secret", encoding="utf-8")
    (racine / "fichier.db").write_bytes(b"base de donnees")
    return racine


@pytest.fixture
def racine_code(tmp_path: Path) -> Path:
    return _racine_code(tmp_path)


def _operateur(client: TestClient, conn: sqlite3.Connection) -> str:
    securite.creer_operateur(conn, "admin", "motdepasse123")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "admin", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _officine_signee(conn: sqlite3.Connection) -> tuple[str, Ed25519PrivateKey]:
    """Une officine activée avec une clé privée de test."""
    cle_privee = Ed25519PrivateKey.generate()
    id_public = str(uuid.uuid4())
    officine_id = parc.creer_officine(conn, id_public, "Pharmacie Test", "Cotonou")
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
    return id_public, cle_privee


def _entetes_telechargement(
    cle_privee: Ed25519PrivateKey,
    *,
    id_public: str,
    chemin: str,
    horodatage: int | str,
    nonce: str,
) -> dict[str, str]:
    return {
        "X-Officine-Id": id_public,
        "X-Horodatage": str(horodatage),
        "X-Nonce": nonce,
        "X-Signature": signature.signer(
            cle_privee,
            "GET",
            chemin,
            horodatage,
            nonce,
            b"",
        ),
    }


def test_publication_sans_jeton_renvoie_401(client, racine_code, monkeypatch):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    reponse = client.post("/api/paquets", json={})
    assert reponse.status_code == 401


def test_publication_cree_archive_manifeste_et_ligne(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)

    reponse = client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"notes": "Premier paquet de test"},
    )
    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["version"] == "0.99.0"
    assert corps["version_schema_cible"] == 99
    assert corps["notes"] == "Premier paquet de test"
    assert corps["empreinte_archive"]
    assert corps["signature_manifeste"]

    dossier = config.DOSSIER_PAQUETS / "0.99.0"
    assert (dossier / "paquet.tar.gz").exists()
    assert (dossier / "manifeste.json").exists()

    manifeste_bytes = (dossier / "manifeste.json").read_bytes()
    assert paquets_module.verifier_signature(
        manifeste_bytes, corps["signature_manifeste"]
    )
    manifeste = json.loads(manifeste_bytes)
    assert manifeste["version"] == "0.99.0"
    assert manifeste["version_schema_cible"] == 99
    assert manifeste["empreinte_archive"] == corps["empreinte_archive"]

    assert paquets_module.empreinte_archive_valide(
        dossier / "paquet.tar.gz", corps["empreinte_archive"]
    )


def test_archive_exclut_donnees_locales_et_secrets(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )

    archive = config.DOSSIER_PAQUETS / "0.99.0" / "paquet.tar.gz"
    noms = []
    with tarfile.open(archive, "r:gz") as tf:
        noms = [m.name for m in tf.getmembers()]
    assert "VERSION" in noms
    assert "serveur/core/migrations.py" in noms
    assert "README.md" in noms
    assert not any(".git" in n for n in noms)
    assert not any(n.endswith(".db") for n in noms)


def test_liste_et_retrait_paquet(client, conn, racine_code, monkeypatch):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"notes": "A retirer"},
    )

    liste = client.get(
        "/api/paquets", headers={"Authorization": f"Bearer {jeton}"}
    )
    assert liste.status_code == 200
    assert len(liste.json()) == 1
    assert liste.json()[0]["retire_le"] == ""

    retrait = client.post(
        "/api/paquets/0.99.0/retirer",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert retrait.status_code == 200, retrait.text
    assert retrait.json()["retire_le"] != ""

    deuxieme = client.post(
        "/api/paquets/0.99.0/retirer",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert deuxieme.status_code == 409


def test_double_publication_meme_version_renvoie_409(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    premiere = client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    assert premiere.status_code == 201
    seconde = client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    assert seconde.status_code == 409


def test_telechargement_sans_signature_renvoie_401(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    assert client.get("/api/paquets/0.99.0/telecharger").status_code == 401


def test_telechargement_reussi_pour_officine_licenciee(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    pub = client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    assert pub.status_code == 201

    id_public, cle_privee = _officine_signee(conn)
    nonce = str(uuid.uuid4())
    entetes = _entetes_telechargement(
        cle_privee,
        id_public=id_public,
        chemin="/api/paquets/0.99.0/telecharger",
        horodatage=int(time.time()),
        nonce=nonce,
    )
    reponse = client.get(
        "/api/paquets/0.99.0/telecharger", headers=entetes
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["version"] == "0.99.0"
    assert "manifeste" in corps
    assert "archive_base64" in corps

    archive_bytes = base64.b64decode(corps["archive_base64"])
    with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:gz") as tf:
        noms = [m.name for m in tf.getmembers()]
    assert "VERSION" in noms


def test_telechargement_archive_corrompue_renvoie_erreur(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )

    archive = config.DOSSIER_PAQUETS / "0.99.0" / "paquet.tar.gz"
    contenu = archive.read_bytes()
    contenu_corrompu = contenu[:-1] + bytes([contenu[-1] ^ 0xFF])
    archive.write_bytes(contenu_corrompu)

    id_public, cle_privee = _officine_signee(conn)
    entetes = _entetes_telechargement(
        cle_privee,
        id_public=id_public,
        chemin="/api/paquets/0.99.0/telecharger",
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )
    reponse = client.get(
        "/api/paquets/0.99.0/telecharger", headers=entetes
    )
    assert reponse.status_code == 500


def test_telechargement_paquet_retire_renvoie_410(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    client.post(
        "/api/paquets/0.99.0/retirer",
        headers={"Authorization": f"Bearer {jeton}"},
    )

    id_public, cle_privee = _officine_signee(conn)
    entetes = _entetes_telechargement(
        cle_privee,
        id_public=id_public,
        chemin="/api/paquets/0.99.0/telecharger",
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )
    reponse = client.get(
        "/api/paquets/0.99.0/telecharger", headers=entetes
    )
    assert reponse.status_code == 410


def test_telechargement_officine_inactive_renvoie_401(
    client, conn, racine_code, monkeypatch
):
    monkeypatch.setattr(config, "RACINE_CODE", racine_code)
    jeton = _operateur(client, conn)
    client.post(
        "/api/paquets",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )

    # Officine avec licence expirée.
    cle_privee = Ed25519PrivateKey.generate()
    id_public = str(uuid.uuid4())
    officine_id = parc.creer_officine(conn, id_public, "Pharmacie Test", "Cotonou")
    parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2000-01-01",
        operateur="admin",
    )
    parc.enregistrer_cle_publique(
        conn,
        officine_id,
        cles.encoder_cle_publique(cle_privee.public_key()),
    )

    entetes = _entetes_telechargement(
        cle_privee,
        id_public=id_public,
        chemin="/api/paquets/0.99.0/telecharger",
        horodatage=int(time.time()),
        nonce=str(uuid.uuid4()),
    )
    reponse = client.get(
        "/api/paquets/0.99.0/telecharger", headers=entetes
    )
    assert reponse.status_code == 401
