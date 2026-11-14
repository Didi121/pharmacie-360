"""SA-17 — maintenance côté console (jeton via remontée signée)."""
from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from console import base_donnees as console_base
from console import config as console_config
from console import cles as console_cles
from console import maintenance_console
from console import parc as console_parc
from console import securite as console_securite
from console import main as console_main
from serveur.core import (
    base_donnees,
    config,
    file_remontee,
    licence,
    officine,
    securite,
)
from serveur.main import app

WRAP = "console-secret-wrap-32-characters!!"
MOTIF = "Intervention hotline distance console"
ID_PUBLIC = "11111111-1111-4111-8111-111111111112"


@pytest.fixture
def console_app(tmp_path, monkeypatch):
    monkeypatch.setattr(console_config, "CHEMIN_BASE", tmp_path / "console.db")
    monkeypatch.setattr(console_config, "CHEMIN_CLE_PRIVEE", tmp_path / "console.key")
    monkeypatch.setattr(console_config, "MODE", "dev")
    monkeypatch.setattr(console_config, "SECRET", WRAP)
    monkeypatch.setattr(console_config, "COUT_BCRYPT", 4)
    with TestClient(console_main.app):
        pass
    return console_main.app


@pytest.fixture
def console_client(console_app):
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

        def get(self, url, *, headers=None, **kwargs):
            with TestClient(console_app) as client:
                chemin = url.split("console.test", 1)[-1]
                reponse = client.get(chemin, headers=headers or {})
            return ReponseConsole(reponse)

    return ClientConsole


@pytest.fixture
def client(tmp_path, monkeypatch, console_app):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "pharmacie.db")
    monkeypatch.setattr(config, "CHEMIN_CLE_OFFICINE", tmp_path / "officine.key")
    monkeypatch.setattr(config, "CONSOLE_URL", "http://testconsole")
    monkeypatch.setenv("PHARMACIE_CONSOLE_WRAP", WRAP)
    monkeypatch.setattr(
        console_config, "URL_OFFICINE_CALLBACK", "http://caisse.test"
    )
    base_donnees.initialiser_base()
    with TestClient(app, base_url="http://caisse.test") as test_client:
        yield test_client


@pytest.fixture
def conn(client):
    connexion = base_donnees.connexion()
    yield connexion
    connexion.close()


def _preparer_console(conn_console: sqlite3.Connection, cle_pub_off: str) -> None:
    oid = console_parc.creer_officine(
        conn_console, ID_PUBLIC, "Pharmacie Test", "Cotonou"
    )
    console_parc.emettre_licence(
        conn_console, oid, formule="essai", expire_le="2099-12-31", operateur="admin"
    )
    console_parc.enregistrer_cle_publique(conn_console, oid, cle_pub_off)
    console_securite.creer_operateur(conn_console, "op.sa17", "motdepasse123")


def _preparer_officine(conn: sqlite3.Connection, cle_pub_console: str) -> int:
    officine.enregistrer_officine(conn, nom="Test", ville="Cotonou")
    conn.execute("UPDATE officine SET id_public = ? WHERE id = 1", (ID_PUBLIC,))
    conn.execute(
        "UPDATE officine SET cle_publique_console = ? WHERE id = 1",
        (cle_pub_console,),
    )
    licence.enregistrer_licence(conn, "P360-ABCD-EFGH-JKLM")
    conn.execute(
        "UPDATE licence_locale SET statut = 'active', expire_le = '2099-12-31' "
        "WHERE id = 1"
    )
    conn.commit()
    pharmacien = securite.creer_utilisateur(conn, "dr.sa17", "motdepasse123", "pharmacien")
    securite.definir_permissions(
        conn, pharmacien, ["gerer_acces"], par_utilisateur_id=pharmacien
    )
    return pharmacien


def test_console_refuse_sans_ouverture(client, conn, console_app):
    conn_c = console_base.connexion()
    try:
        oid = console_parc.creer_officine(
            conn_c, ID_PUBLIC, "Pharmacie Test", "Cotonou"
        )
        console_parc.emettre_licence(
            conn_c, oid, formule="essai", expire_le="2099-12-31", operateur="admin"
        )
        console_securite.creer_operateur(conn_c, "op.sa17", "motdepasse123")
    finally:
        conn_c.close()
    with TestClient(console_app) as console:
        jeton_op = console.post(
            "/api/auth/connexion",
            json={"nom_utilisateur": "op.sa17", "mot_de_passe": "motdepasse123"},
        ).json()["jeton"]
        refus = console.get(
            f"/api/officines/{ID_PUBLIC}/maintenance/sante",
            headers={"Authorization": f"Bearer {jeton_op}"},
        )
    assert refus.status_code == 403


def test_remontee_ouverture_et_sante_operateur(
    client, conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    cle_pub_console = console_cles.cle_publique_base64()
    from serveur.core import cles

    cle_pub_off = cles.encoder_cle_publique(cles.charger_ou_creer_cle_privee().public_key())

    conn_c = console_base.connexion()
    try:
        _preparer_console(conn_c, cle_pub_off)
    finally:
        conn_c.close()

    _preparer_officine(conn, cle_pub_console)

    jeton = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.sa17", "mot_de_passe": "motdepasse123"},
    ).json()["jeton"]
    ouverture = client.post(
        "/api/maintenance/acces",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"motif": MOTIF, "duree_minutes": 30},
    )
    assert ouverture.status_code == 200, ouverture.text
    jeton_maint = ouverture.json()["jeton"]
    assert file_remontee.envoyer_file(conn)["envoyees"] == 1

    conn_c = console_base.connexion()
    try:
        off = console_parc.obtenir_officine(conn_c, ID_PUBLIC)
        assert maintenance_console.jeton_actif(conn_c, int(off["id"])) == jeton_maint
    finally:
        conn_c.close()

    # Mock du callback console → caisse (même processus de test).
    import console.routes.maintenance as route_maint

    def _get(url, *, headers=None, timeout=10.0):
        reponse = client.get("/api/maintenance/sante", headers=headers or {})

        class ReponseOfficine:
            status_code = reponse.status_code
            text = reponse.text

            @staticmethod
            def json():
                return reponse.json()

        return ReponseOfficine()

    monkeypatch.setattr(route_maint.httpx, "get", _get)

    with TestClient(console_app) as console:
        op = console.post(
            "/api/auth/connexion",
            json={"nom_utilisateur": "op.sa17", "mot_de_passe": "motdepasse123"},
        ).json()["jeton"]
        sante = console.get(
            f"/api/officines/{ID_PUBLIC}/maintenance/sante",
            headers={"Authorization": f"Bearer {op}"},
        )
    assert sante.status_code == 200, sante.text

    vente = client.post(
        "/api/ventes",
        headers={"Authorization": f"Maintenance {jeton_maint}"},
        json={"lignes": [], "mode_paiement": "especes"},
    )
    assert vente.status_code == 403
    export = client.get(
        "/api/export/ventes",
        headers={"Authorization": f"Maintenance {jeton_maint}"},
    )
    assert export.status_code == 403

    actions_officine = {
        ligne["action"]
        for ligne in conn.execute(
            "SELECT action FROM journal WHERE action LIKE '%acces_maintenance'"
        )
    }
    assert "ouverture_acces_maintenance" in actions_officine

    conn_c = console_base.connexion()
    try:
        actions_console = {
            ligne["action"]
            for ligne in conn_c.execute(
                "SELECT action FROM journal_console WHERE action LIKE 'maintenance_%'"
            )
        }
    finally:
        conn_c.close()
    assert "maintenance_ouverte" in actions_console

    fermeture = client.post(
        "/api/maintenance/acces/fermer",
        headers={"Authorization": f"Bearer {jeton}"},
        json={},
    )
    assert fermeture.status_code == 200, fermeture.text
    assert file_remontee.envoyer_file(conn)["envoyees"] >= 1

    actions_officine = {
        ligne["action"]
        for ligne in conn.execute(
            "SELECT action FROM journal WHERE action LIKE '%acces_maintenance'"
        )
    }
    assert "fermeture_acces_maintenance" in actions_officine
    conn_c = console_base.connexion()
    try:
        actions_console = {
            ligne["action"]
            for ligne in conn_c.execute("SELECT action FROM journal_console")
        }
        off = console_parc.obtenir_officine(conn_c, ID_PUBLIC)
        assert maintenance_console.jeton_actif(conn_c, int(off["id"])) is None
    finally:
        conn_c.close()
    assert "maintenance_fermee" in actions_console


def test_expiration_annonce_la_fermeture(
    client, conn, console_app, console_client, monkeypatch
):
    from datetime import datetime, timedelta, timezone

    from serveur.core import acces_maintenance

    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )
    cle_pub_console = console_cles.cle_publique_base64()
    from serveur.core import cles

    cle_pub_off = cles.encoder_cle_publique(
        cles.charger_ou_creer_cle_privee().public_key()
    )
    conn_c = console_base.connexion()
    try:
        _preparer_console(conn_c, cle_pub_off)
    finally:
        conn_c.close()
    _preparer_officine(conn, cle_pub_console)

    debut = datetime(2026, 11, 14, 8, 0, tzinfo=timezone.utc)
    acces_maintenance.fixer_horloge(lambda: debut)
    jeton = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.sa17", "mot_de_passe": "motdepasse123"},
    ).json()["jeton"]
    ouverture = client.post(
        "/api/maintenance/acces",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"motif": MOTIF, "duree_minutes": 30},
    )
    assert ouverture.status_code == 200, ouverture.text
    jeton_maint = ouverture.json()["jeton"]
    file_remontee.envoyer_file(conn)

    acces_maintenance.fixer_horloge(lambda: debut + timedelta(minutes=31))
    refuse = client.get(
        "/api/maintenance/sante",
        headers={"Authorization": f"Maintenance {jeton_maint}"},
    )
    assert refuse.status_code == 401
    file_remontee.envoyer_file(conn)
    acces_maintenance.reinitialiser_horloge()

    conn_c = console_base.connexion()
    try:
        actions = {
            ligne["action"]
            for ligne in conn_c.execute("SELECT action FROM journal_console")
        }
        off = console_parc.obtenir_officine(conn_c, ID_PUBLIC)
        assert maintenance_console.jeton_actif(conn_c, int(off["id"])) is None
    finally:
        conn_c.close()
    assert "maintenance_fermee" in actions


def test_wrap_absent_refuse_avant_ouverture(client, conn, monkeypatch):
    monkeypatch.delenv("PHARMACIE_CONSOLE_WRAP", raising=False)
    cle_pub_console = console_cles.cle_publique_base64()
    _preparer_officine(conn, cle_pub_console)
    jeton = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.sa17", "mot_de_passe": "motdepasse123"},
    ).json()["jeton"]
    reponse = client.post(
        "/api/maintenance/acces",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"motif": MOTIF, "duree_minutes": 30},
    )
    assert reponse.status_code == 400, reponse.text
    assert conn.execute("SELECT COUNT(*) FROM acces_maintenance").fetchone()[0] == 0