"""Envoi signé de la file vers la console — SA-10 (issue #61).

Les tests lancent une vraie console FastAPI en mémoire (via un transport ASGI)
et vérifient l'aller-retour signé, le rejeu idempotent, la conservation de la
file en cas de panne, et l'absence de données métier dans le JSON envoyé.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from console import base_donnees as console_base
from console import cles as console_cles
from console import config as console_config
from console import main as console_main
from console import parc as console_parc
from serveur.core import (
    base_donnees,
    cles,
    config,
    file_remontee,
    licence,
    officine,
    sante,
    sauvegardes,
    securite,
    stock,
)
from serveur.main import app


@pytest.fixture
def console_app(tmp_path, monkeypatch):
    """Console temporaire avec sa propre base et sa propre clé."""
    monkeypatch.setattr(
        console_config, "CHEMIN_BASE", tmp_path / "console.db"
    )
    monkeypatch.setattr(
        console_config, "CHEMIN_CLE_PRIVEE", tmp_path / "console.key"
    )
    monkeypatch.setattr(console_config, "MODE", "dev")
    monkeypatch.setattr(
        console_config, "SECRET", "console-secret-de-test-32-caracteres-minimum"
    )
    monkeypatch.setattr(console_config, "COUT_BCRYPT", 4)

    # Force le lifespan à initialiser la base.
    with TestClient(console_main.app) as _:
        pass

    return console_main.app


@pytest.fixture
def console_client(console_app):
    """Un client factice qui route les requêtes vers la console en mémoire."""

    class ReponseConsole:
        def __init__(self, reponse):
            self.status_code = reponse.status_code
            self.headers = reponse.headers
            self.content = reponse.content

    class ClientConsole:
        def __init__(self, *args, **kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *args, **kwargs):
            return False

        def post(self, url, *, headers=None, content=None):
            with TestClient(console_app) as client:
                reponse = client.post(
                    "/api/remontees", headers=headers or {}, content=content
                )
            return ReponseConsole(reponse)

    return ClientConsole


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Client de test de la caisse sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "pharmacie.db")
    monkeypatch.setattr(
        config, "CHEMIN_CLE_OFFICINE", tmp_path / "officine.key"
    )
    monkeypatch.setattr(config, "CONSOLE_URL", "http://testconsole")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def conn(client):
    connexion = base_donnees.connexion()
    yield connexion
    connexion.close()


def _preparer_console(
    conn_console: sqlite3.Connection, cle_publique_officine: str, id_public: str
) -> None:
    """Crée une officine active sur la console et épingle la clé de l'officine."""
    officine_id = console_parc.creer_officine(
        conn_console, id_public, "Pharmacie Test", "Cotonou"
    )
    console_parc.emettre_licence(
        conn_console,
        officine_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )
    console_parc.enregistrer_cle_publique(
        conn_console, officine_id, cle_publique_officine
    )


def _preparer_officine_locale(
    conn: sqlite3.Connection, id_public: str, cle_publique_console: str
) -> None:
    """Crée l'identité locale et épingle la clé publique de la console."""
    officine.enregistrer_officine(
        conn, nom="Pharmacie Test", ville="Cotonou"
    )
    # Force le même identifiant public que sur la console.
    conn.execute(
        "UPDATE officine SET id_public = ? WHERE id = 1", (id_public,)
    )
    conn.execute(
        "UPDATE officine SET cle_publique_console = ? WHERE id = 1",
        (cle_publique_console,),
    )
    conn.commit()


def _licence_active(conn: sqlite3.Connection) -> None:
    """Active la licence locale (shortcut pour les tests)."""
    # Alphabet sans I, O, 0, 1.
    licence.enregistrer_licence(conn, "P360-ABCD-EFGH-JKLM")
    conn.execute(
        "UPDATE licence_locale SET statut = 'active', "
        "expire_le = '2099-12-31' WHERE id = 1"
    )
    conn.commit()


def test_envoi_reussi_marque_ligne_et_cree_remontee_console(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )

    id_public = "11111111-1111-4111-8111-111111111111"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
    finally:
        conn_console.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)

    instantane = sante.enregistrer_instantane(conn)
    assert file_remontee.compter_en_attente(conn) == 1

    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 1
    assert resultat["restantes"] == 0
    assert resultat["raison"] == ""

    ligne = conn.execute(
        "SELECT * FROM file_remontee WHERE type = 'sante'"
    ).fetchone()
    assert ligne["envoye_le"] != ""
    assert ligne["tentatives"] == 0

    conn_console = console_base.connexion()
    try:
        remontee = conn_console.execute(
            "SELECT * FROM remontees"
        ).fetchone()
        assert remontee is not None
        assert remontee["type"] == "sante"
        charge = json.loads(remontee["charge_json"])
        assert charge["version_schema"] == instantane["version_schema"]
        assert "version_application" in charge
        assert "nom" not in charge
        assert "total_ventes" not in charge
    finally:
        conn_console.close()


def test_rejeu_meme_cle_ne_cree_pas_deux_lignes_console(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )

    id_public = "22222222-2222-4222-8222-222222222222"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
    finally:
        conn_console.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)

    cle = "6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c"
    file_remontee.empiler(conn, "sante", {"a": 1}, cle_idempotence=cle)

    assert file_remontee.envoyer_file(conn)["envoyees"] == 1
    assert file_remontee.envoyer_file(conn)["envoyees"] == 0

    conn_console = console_base.connexion()
    try:
        assert (
            conn_console.execute("SELECT COUNT(*) FROM remontees").fetchone()[0]
            == 1
        )
    finally:
        conn_console.close()


def test_compte_rendu_mise_a_jour_est_envoye_a_la_console(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )

    id_public = "77777777-7777-4777-8777-777777777777"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
    finally:
        conn_console.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)
    file_remontee.empiler(
        conn,
        "mise_a_jour",
        {"version": "0.99.0", "statut": "reussi", "code": "ok"},
        cle_idempotence="dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    )

    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 1

    conn_console = console_base.connexion()
    try:
        deploiement = conn_console.execute("SELECT * FROM deploiements").fetchone()
        assert deploiement is not None
        assert deploiement["version"] == "0.99.0"
        assert deploiement["statut"] == "reussi"
        assert deploiement["code"] == "ok"
    finally:
        conn_console.close()


def test_console_injoignable_conserve_la_file_et_incremente_les_tentatives(
    client, conn, monkeypatch
):
    """Aucune console n'écoute le port : la ligne reste et tentatives augmente."""
    _preparer_officine_locale(
        conn,
        "33333333-3333-4333-8333-333333333333",
        console_cles.encoder_cle_publique(Ed25519PrivateKey.generate().public_key()),
    )
    _licence_active(conn)
    file_remontee.empiler(conn, "sante", {"a": 1})

    class ClientQuiEchoue(httpx.Client):
        def post(self, *args, **kwargs):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(
        file_remontee,
        "httpx",
        type("H", (), {"Client": ClientQuiEchoue, "RequestError": httpx.RequestError}),
    )

    reference = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(file_remontee, "_utc_now", lambda: reference)

    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 0
    assert resultat["raison"] == "echec_envoi"

    ligne = conn.execute("SELECT * FROM file_remontee").fetchone()
    assert ligne["envoye_le"] == ""
    assert ligne["tentatives"] == 1
    assert ligne["derniere_erreur_code"] == "reseau"
    assert ligne["prochaine_tentative"] == "2026-01-01 12:00:30"


def test_sans_url_console_aucun_appel_reseau(
    client, conn, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "")
    file_remontee.empiler(conn, "sante", {"a": 1})
    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 0
    assert resultat["raison"] == "console_non_configuree"
    assert file_remontee.compter_en_attente(conn) == 1


def test_licence_inactive_n_envoie_rien(client, conn, console_app, console_client, monkeypatch):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    id_public = "44444444-4444-4444-8444-444444444444"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
    finally:
        conn_console.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    licence.enregistrer_licence(conn, "P360-MNPQ-RSTU-VWXY")

    file_remontee.empiler(conn, "sante", {"a": 1})
    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == 0
    assert resultat["raison"] == "licence_inactive"


def test_charge_sauvegarde_ne_contient_pas_de_chemin_absolu(
    client, conn, console_app, console_client, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    id_public = "55555555-5555-4555-8555-555555555555"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
    finally:
        conn_console.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)

    fichier = tmp_path / "sauvegarde.db"
    fichier.write_bytes(b"abc" * 100)
    sauvegardes.enregistrer_evenement(conn, fichier=str(fichier), succes=True)

    file_remontee.envoyer_file(conn)

    conn_console = console_base.connexion()
    try:
        remontee = conn_console.execute(
            "SELECT charge_json FROM remontees WHERE type = 'sauvegarde'"
        ).fetchone()
        assert remontee is not None
        charge = json.loads(remontee["charge_json"])
        assert "tmp_path" not in json.dumps(charge)
        assert str(fichier.parent) not in json.dumps(charge)
        assert charge["fichier"] == "sauvegarde.db"
    finally:
        conn_console.close()


def _activer_licence_avec_console(
    conn: sqlite3.Connection,
    *,
    id_public: str,
    statut_console: str = "active",
) -> None:
    """Prépare l'officine locale et la console, puis active la licence."""
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)

    conn_console = console_base.connexion()
    try:
        _preparer_console(conn_console, cle_publique_officine, id_public)
        if statut_console != "active":
            officine_console = console_parc.obtenir_officine(
                conn_console, id_public
            )
            assert officine_console is not None
            console_parc.suspendre_licence(
                conn_console,
                int(officine_console["id"]),
                motif="Test d'intégration",
                operateur="admin",
            )
    finally:
        conn_console.close()


def _vendre(client, conn: sqlite3.Connection) -> int:
    """Crée un compte et un produit, puis tente une vente via l'API."""
    suffixe = uuid.uuid4().hex[:8]
    nom = f"dr.licence{suffixe}"
    utilisateur_id = securite.creer_utilisateur(
        conn, nom, "motdepasse123", "pharmacien"
    )
    produit_id = stock.ajouter_medicament(
        conn,
        code=f"LIC-INT-{suffixe}",
        nom="Produit Licence",
        prix_vente_min=500,
        stock=5,
        utilisateur_id=utilisateur_id,
    )
    connexion = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert connexion.status_code == 200, connexion.text
    return client.post(
        "/api/ventes",
        headers={"Authorization": f"Bearer {connexion.json()['jeton']}"},
        json={"lignes": [{"medicament_id": produit_id, "quantite": 1}]},
    ).status_code


def test_la_reponse_signee_met_a_jour_verifiee_le(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    id_public = "88888888-8888-4888-8888-888888888888"
    _activer_licence_avec_console(conn, id_public=id_public)

    avant = licence.lire_licence(conn)
    assert avant is not None and avant["verifiee_le"] == ""
    sante.enregistrer_instantane(conn)
    assert file_remontee.envoyer_file(conn)["envoyees"] == 1

    apres = licence.lire_licence(conn)
    assert apres is not None
    assert apres["statut"] == "active"
    assert apres["verifiee_le"] != ""


def test_suspension_puis_retablissement_par_la_console(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    id_public = "99999999-9999-4999-8999-999999999999"
    _activer_licence_avec_console(conn, id_public=id_public)

    # Premier échange : la console confirme la licence active.
    sante.enregistrer_instantane(conn)
    assert file_remontee.envoyer_file(conn)["envoyees"] == 1
    assert licence.lire_licence(conn)["statut"] == "active"
    assert _vendre(client, conn) == 201

    # La console suspend ; le prochain échange met la licence locale à jour.
    conn_console = console_base.connexion()
    try:
        officine_console = console_parc.obtenir_officine(conn_console, id_public)
        assert officine_console is not None
        console_parc.suspendre_licence(
            conn_console,
            int(officine_console["id"]),
            motif="Impayé",
            operateur="admin",
        )
    finally:
        conn_console.close()

    sante.enregistrer_instantane(conn)
    assert file_remontee.envoyer_file(conn)["envoyees"] == 1
    assert licence.lire_licence(conn)["statut"] == "suspendue"
    assert _vendre(client, conn) == 403

    # La console rétablit ; même suspendue localement, l'officine continue
    # d'envoyer pour recevoir l'annonce signée.
    conn_console = console_base.connexion()
    try:
        officine_console = console_parc.obtenir_officine(conn_console, id_public)
        assert officine_console is not None
        console_parc.retablir_licence(
            conn_console,
            int(officine_console["id"]),
            motif="Paiement reçu",
            operateur="admin",
        )
    finally:
        conn_console.close()

    sante.enregistrer_instantane(conn)
    assert file_remontee.envoyer_file(conn)["envoyees"] == 1
    assert licence.lire_licence(conn)["statut"] == "active"
    assert _vendre(client, conn) == 201


def test_vente_ne_declenche_pas_l_envoi(client, conn):
    """POST /api/ventes n'appelle pas envoyer_file : la vente répond normalement."""
    securite.creer_utilisateur(conn, "vendeur", "motdepasse123", "vendeur")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "vendeur", "mot_de_passe": "motdepasse123"},
    )
    jeton = reponse.json()["jeton"]

    # La vente n'a pas besoin de console pour répondre. Même si elle est 422
    # ici (pas de produit), elle ne doit pas créer de ligne de file.
    reponse = client.post(
        "/api/ventes",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"lignes": [], "montant_recu": 0},
    )
    assert reponse.status_code < 500
    # Aucune ligne de file n'a été créée par la vente.
    assert conn.execute("SELECT COUNT(*) FROM file_remontee").fetchone()[0] == 0
