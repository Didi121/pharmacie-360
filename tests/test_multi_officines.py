"""Plusieurs officines sur la console — SA-19 (issue #70).

Deux officines coexistent sans fuite de remontées ni de copies de journal,
la signature croisée est refusée, une suspension n'atteint pas l'autre, et
aucun passe-droit « Sambo » n'existe dans le code de licence.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from console import base_donnees as console_base
from console import cles as console_cles
from console import config as console_config
from console import main as console_main
from console import parc as console_parc
from console import securite as console_securite
from console import signature as console_signature
from serveur.core import base_donnees, config, file_remontee

RACINE = Path(__file__).resolve().parents[1]

ID_OFFICINE_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ID_OFFICINE_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"

_RE_UUID_DUR = re.compile(
    r"""(?:id_public|officine_id|nom_officine|nom)\s*(?:==|!=|in)\s*"""
    r"""["'][0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}["']""",
    re.IGNORECASE,
)


def _sources_applicatives(*, racines: tuple[str, ...]) -> list[Path]:
    chemins: list[Path] = []
    for nom in racines:
        racine = RACINE / nom
        for chemin in racine.rglob("*.py"):
            parties = set(chemin.parts)
            if "tests" in parties or "__pycache__" in parties:
                continue
            chemins.append(chemin)
    assert chemins
    return chemins


def _corps_sante(marqueur: str) -> bytes:
    charge = {
        "type": "sante",
        "cle_idempotence": str(uuid.uuid4()),
        "etat": "ok",
        "marqueur_test": marqueur,
    }
    return json.dumps(charge, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _entetes_remontee(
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
        "X-Signature": console_signature.signer(
            cle_privee,
            "POST",
            "/api/remontees",
            horodatage,
            nonce,
            corps,
        ),
    }


def _operateur(client: TestClient, conn: sqlite3.Connection) -> str:
    console_securite.creer_operateur(conn, "admin", "motdepasse123")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "admin", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _officine_signee(
    conn: sqlite3.Connection,
    *,
    id_public: str,
    nom: str,
) -> Ed25519PrivateKey:
    """Crée une officine licenciée avec sa propre paire Ed25519."""
    cle_privee = Ed25519PrivateKey.generate()
    officine_id = console_parc.creer_officine(conn, id_public, nom, "Cotonou")
    console_parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )
    console_parc.enregistrer_cle_publique(
        conn,
        officine_id,
        console_cles.encoder_cle_publique(cle_privee.public_key()),
    )
    return cle_privee


@pytest.fixture
def console_client(tmp_path, monkeypatch):
    monkeypatch.setattr(console_config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(
        console_config, "CHEMIN_CLE_PRIVEE", tmp_path / "console.key"
    )
    monkeypatch.setattr(console_config, "MODE", "dev")
    monkeypatch.setattr(
        console_config, "SECRET", "console-secret-de-test-32-caracteres-minimum"
    )
    monkeypatch.setattr(console_config, "COUT_BCRYPT", 4)
    with TestClient(console_main.app) as client:
        yield client


@pytest.fixture
def console_conn(console_client):
    connexion = console_base.connexion()
    yield connexion
    connexion.close()


def test_liste_operateur_voit_deux_officines_sans_melange(
    console_client, console_conn
):
    jeton = _operateur(console_client, console_conn)
    _officine_signee(console_conn, id_public=ID_OFFICINE_A, nom="Officine A")
    _officine_signee(console_conn, id_public=ID_OFFICINE_B, nom="Officine B")
    console_conn.execute(
        "INSERT INTO copies_journal (officine_id, journal_id, auteur, action, details) "
        "VALUES (?, 1, 'dr.a', 'connexion', 'Connexion A')",
        (1,),
    )
    console_conn.commit()

    liste = console_client.get(
        "/api/officines", headers={"Authorization": f"Bearer {jeton}"}
    )
    assert liste.status_code == 200, liste.text
    corps = liste.json()
    assert len(corps) == 2
    a = next(item for item in corps if item["id_public"] == ID_OFFICINE_A)
    b = next(item for item in corps if item["id_public"] == ID_OFFICINE_B)
    assert a["nb_copies_journal"] == 1
    assert b["nb_copies_journal"] == 0


def test_remontee_de_a_absente_du_detail_de_b(console_client, console_conn):
    jeton = _operateur(console_client, console_conn)
    cle_a = _officine_signee(
        console_conn, id_public=ID_OFFICINE_A, nom="Officine A"
    )
    _officine_signee(console_conn, id_public=ID_OFFICINE_B, nom="Officine B")

    corps = _corps_sante("uniquement-A")
    acceptee = console_client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes_remontee(cle_a, id_public=ID_OFFICINE_A, corps=corps),
    )
    assert acceptee.status_code == 200, acceptee.text

    detail_a = console_client.get(
        f"/api/officines/{ID_OFFICINE_A}",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    detail_b = console_client.get(
        f"/api/officines/{ID_OFFICINE_B}",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert detail_a.status_code == 200, detail_a.text
    assert detail_b.status_code == 200, detail_b.text
    fiche_a = detail_a.json()
    fiche_b = detail_b.json()

    assert fiche_a["derniere_sante"] != ""
    assert fiche_b["derniere_sante"] == ""
    assert "uniquement-A" not in detail_b.text
    assert fiche_b["copies_journal"] == []

    connexion = console_base.connexion()
    try:
        nb_b = connexion.execute(
            "SELECT COUNT(*) FROM remontees WHERE officine_id = ?",
            (
                console_parc.obtenir_officine(connexion, ID_OFFICINE_B)["id"],
            ),
        ).fetchone()[0]
        assert nb_b == 0
    finally:
        connexion.close()


def test_signature_de_a_refusee_sur_identite_b(console_client, console_conn):
    cle_a = _officine_signee(
        console_conn, id_public=ID_OFFICINE_A, nom="Officine A"
    )
    _officine_signee(console_conn, id_public=ID_OFFICINE_B, nom="Officine B")

    corps = _corps_sante("croisee")
    reponse = console_client.post(
        "/api/remontees",
        content=corps,
        headers=_entetes_remontee(cle_a, id_public=ID_OFFICINE_B, corps=corps),
    )
    assert reponse.status_code == 401
    assert reponse.json()["detail"] == console_signature.MESSAGE_401


def test_suspendre_a_ne_change_pas_le_statut_de_b(console_client, console_conn):
    jeton = _operateur(console_client, console_conn)
    a_id = console_parc.creer_officine(
        console_conn, ID_OFFICINE_A, "Officine A", "Cotonou"
    )
    console_parc.emettre_licence(
        console_conn,
        a_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )
    b_id = console_parc.creer_officine(
        console_conn, ID_OFFICINE_B, "Officine B", "Cotonou"
    )
    console_parc.emettre_licence(
        console_conn,
        b_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )

    suspendue = console_client.post(
        f"/api/officines/{ID_OFFICINE_A}/licence/suspendre",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"motif": "Test isolation SA-19"},
    )
    assert suspendue.status_code == 200, suspendue.text

    statut_a = console_conn.execute(
        "SELECT statut FROM licences WHERE officine_id = ? ORDER BY id DESC LIMIT 1",
        (a_id,),
    ).fetchone()[0]
    statut_b = console_conn.execute(
        "SELECT statut FROM licences WHERE officine_id = ? ORDER BY id DESC LIMIT 1",
        (b_id,),
    ).fetchone()[0]
    assert statut_a == "suspendue"
    assert statut_b == "active"


def test_deux_bases_locales_ont_chacune_leur_file(tmp_path, monkeypatch):
    """Chaque officine possède sa propre file de remontée, sans partage."""
    for suffixe in ("a", "b"):
        base = tmp_path / f"pharmacie_{suffixe}.db"
        monkeypatch.setattr(config, "CHEMIN_BASE", base)
        monkeypatch.setattr(config, "CHEMIN_CLE_OFFICINE", tmp_path / f"{suffixe}.key")
        base_donnees.initialiser_base()
        connexion = base_donnees.connexion()
        try:
            file_remontee.empiler(
                connexion, "sante", {"officine": suffixe, "version": "0.3.0"}
            )
        finally:
            connexion.close()

    conn_a = base_donnees.connexion(tmp_path / "pharmacie_a.db")
    conn_b = base_donnees.connexion(tmp_path / "pharmacie_b.db")
    try:
        assert conn_a.execute("SELECT COUNT(*) FROM file_remontee").fetchone()[0] == 1
        assert conn_b.execute("SELECT COUNT(*) FROM file_remontee").fetchone()[0] == 1
        charge_a = json.loads(
            conn_a.execute("SELECT charge_json FROM file_remontee").fetchone()[0]
        )
        charge_b = json.loads(
            conn_b.execute("SELECT charge_json FROM file_remontee").fetchone()[0]
        )
        assert charge_a["officine"] == "a"
        assert charge_b["officine"] == "b"
    finally:
        conn_a.close()
        conn_b.close()


def test_officine_nommee_sambo_suit_le_meme_chemin_licence(console_conn):
    """Le nom « Sambo » ne change ni l'émission ni l'état de la licence."""
    id_sambo = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    id_autre = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    _officine_signee(console_conn, id_public=id_sambo, nom="Pharmacie Sambo")
    _officine_signee(console_conn, id_public=id_autre, nom="Pharmacie du Port")
    sambo = console_parc.obtenir_officine(console_conn, id_sambo)
    autre = console_parc.obtenir_officine(console_conn, id_autre)
    etat_sambo = console_parc.etat_licence(console_conn, int(sambo["id"]))
    etat_autre = console_parc.etat_licence(console_conn, int(autre["id"]))
    assert etat_sambo == etat_autre
    assert etat_sambo["statut"] == "active"


def test_aucun_passe_droit_sambo_ni_uuid_dur_dans_licence():
    """Recherche automatique : pas de branchement sur Sambo ni UUID figé."""
    mots_interdits = ("sambo", "passe_droit", "passe-droit", "privilegie", "privilégi")
    for chemin in _sources_applicatives(racines=("serveur", "console")):
        texte = chemin.read_text(encoding="utf-8")
        texte_min = texte.lower()
        for mot in mots_interdits:
            assert mot not in texte_min, (mot, chemin)

    fichiers_licence = [
        chemin
        for chemin in _sources_applicatives(racines=("serveur", "console"))
        if chemin.name in {"licence.py", "parc.py", "activation.py", "file_remontee.py"}
        or "licence" in chemin.name
    ]
    assert fichiers_licence
    for chemin in fichiers_licence:
        for ligne in chemin.read_text(encoding="utf-8").splitlines():
            ligne_nettoyee = ligne.split("#", 1)[0]
            assert not _RE_UUID_DUR.search(
                ligne_nettoyee
            ), f"UUID en dur suspect : {chemin}:{ligne_nettoyee.strip()}"