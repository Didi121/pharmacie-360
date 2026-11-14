"""Activation locale de la licence — SA-09 (issue #60).

La clé privée Ed25519 de l'officine vit dans `serveur/data/cles/officine.key`
(0600, jamais git). L'activation redemande la clé de licence, l'envoie une fois
à la console, épingle la clé publique de la console et ne stocke jamais la clé
de licence en clair.

Les tests d'intégration démarrent une vraie console uvicorn sur 127.0.0.1 avec
sa propre base et sa propre clé, dans un dossier temporaire.
"""
from __future__ import annotations

import os
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from console import base_donnees as console_base
from console import cles as console_cles
from console import parc as console_parc
from serveur.core import activation, base_donnees, cles, config, licence, migrations
from serveur.core import officine, securite
from serveur.main import app

RACINE = Path(__file__).resolve().parents[1]
SECRET_CONSOLE = "console-secret-de-test-32-caracteres-minimum"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_activation.db")
    monkeypatch.setattr(
        config, "CHEMIN_CLE_OFFICINE", tmp_path / "cles" / "officine.key"
    )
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


@pytest.fixture
def jeton(client) -> str:
    """Un pharmacien connecté, seul autorisé à activer la licence."""
    _creer_compte("dr.activation")
    return _connecter(client, "dr.activation")


def _preparer_identite_et_licence(cle: str) -> str:
    """Crée l'identité locale et enregistre la licence ; renvoie l'id_public."""
    conn = base_donnees.connexion()
    try:
        officine.enregistrer_officine(
            conn, nom="Pharmacie Test", ville="Cotonou"
        )
        licence.enregistrer_licence(conn, cle)
        identite = officine.lire_officine(conn)
    finally:
        conn.close()
    assert identite is not None
    return identite["id_public"]


def _valeurs(conn: sqlite3.Connection):
    """Toutes les valeurs texte d'une base, table par table."""
    tables = [
        ligne["name"]
        for ligne in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        if not ligne["name"].startswith("sqlite_")
    ]
    for table in tables:
        for ligne in conn.execute(f"SELECT * FROM {table}").fetchall():
            for valeur in tuple(ligne):
                if valeur is not None:
                    yield table, str(valeur)


def _port_libre() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return int(prise.getsockname()[1])


def _environ_console(base: Path, cle: Path, publication: Path) -> dict:
    env = os.environ.copy()
    env.update(
        {
            "CONSOLE_BASE": str(base),
            "CONSOLE_CLE_PRIVEE": str(cle),
            "CONSOLE_CLE_PUBLICATION": str(publication),
            "CONSOLE_MODE": "dev",
            "CONSOLE_SECRET": SECRET_CONSOLE,
            "CONSOLE_COUT_BCRYPT": "4",
            "PYTHONPATH": str(RACINE),
        }
    )
    return env


@contextmanager
def _console_demarree(base: Path, cle: Path, publication: Path):
    """Démarre une console uvicorn temporaire et attend /api/sante."""
    port = _port_libre()
    url = f"http://127.0.0.1:{port}"
    console_base.initialiser_base(base)
    processus = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "console.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(RACINE),
        env=_environ_console(base, cle, publication),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(120):
            if processus.poll() is not None:
                sortie = processus.stdout.read() if processus.stdout else ""
                raise RuntimeError(f"La console de test s'est arrêtée :\n{sortie}")
            try:
                if (
                    httpx.get(f"{url}/api/sante", timeout=0.5).status_code
                    == 200
                ):
                    break
            except httpx.RequestError:
                time.sleep(0.1)
        else:
            raise RuntimeError("La console de test n'a pas démarré à temps.")
        yield url
    finally:
        processus.terminate()
        try:
            processus.wait(timeout=5)
        except subprocess.TimeoutExpired:
            processus.kill()
            processus.wait(timeout=5)


@pytest.fixture(scope="module")
def console(tmp_path_factory):
    """Une console de test partagée par les scénarios d'intégration."""
    dossier = tmp_path_factory.mktemp("console-sa09")
    base = dossier / "console.db"
    cle = dossier / "cles" / "console.key"
    publication = dossier / "cles" / "publication.key"
    console_cles.charger_ou_creer_cle_publication(publication)
    with _console_demarree(base, cle, publication) as url:
        yield {"url": url, "base": base, "cle": cle, "publication": publication}


def _licence_console(console: dict, nom: str = "Ancien nom") -> tuple[str, str]:
    """Crée une officine console et une licence ; renvoie (id, clé)."""
    conn = console_base.connexion(console["base"])
    try:
        id_public = str(uuid.uuid4())
        officine_id = console_parc.creer_officine(conn, id_public, nom)
        _, cle = console_parc.emettre_licence(
            conn,
            officine_id,
            formule="essai",
            expire_le="2027-11-12",
            operateur="admin",
        )
    finally:
        conn.close()
    return id_public, cle


def test_cle_privee_officine_creee_en_0600_dans_un_dossier_0700(
    client, tmp_path
):
    chemin = config.CHEMIN_CLE_OFFICINE
    assert not chemin.exists()

    cle = cles.charger_ou_creer_cle_privee()
    assert chemin.exists()
    assert len(chemin.read_bytes()) == cles.LONGUEUR_CLE_PRIVEE
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o600
    assert stat.S_IMODE(chemin.parent.stat().st_mode) == 0o700

    # Une deuxième lecture ne régénère pas la clé.
    assert (
        cles.charger_ou_creer_cle_privee().public_key().public_bytes_raw()
        == cle.public_key().public_bytes_raw()
    )


def test_cle_locale_differente_de_la_cle_console(tmp_path):
    officine_cle = cles.charger_ou_creer_cle_privee(
        tmp_path / "officine" / "officine.key"
    )
    console_cle = console_cles.charger_ou_creer_cle_privee(
        tmp_path / "console" / "console.key"
    )

    assert (
        officine_cle.public_key().public_bytes_raw()
        != console_cle.public_key().public_bytes_raw()
    )
    assert (
        tmp_path / "officine" / "officine.key"
    ).read_bytes() != (tmp_path / "console" / "console.key").read_bytes()


def test_migration_v6_vers_v7_ajoute_cle_publique_console(tmp_path):
    chemin = tmp_path / "pharmacie-v6.db"
    conn = base_donnees.connexion(chemin)
    try:
        conn.executescript(
            """
            CREATE TABLE officine (
                id          INTEGER PRIMARY KEY CHECK (id = 1),
                id_public   TEXT NOT NULL UNIQUE,
                nom         TEXT NOT NULL DEFAULT '',
                ville       TEXT NOT NULL DEFAULT '',
                pays        TEXT NOT NULL DEFAULT 'Bénin',
                cree_le     TEXT NOT NULL DEFAULT (datetime('now')),
                modifie_le  TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO officine (id, id_public, nom, ville)
            VALUES (1, '11111111-1111-4111-8111-111111111111',
                    'Ancienne officine', 'Cotonou');
            PRAGMA user_version = 6;
            """
        )
        conn.commit()
    finally:
        conn.close()

    base_donnees.initialiser_base(chemin)

    conn = base_donnees.connexion(chemin)
    try:
        assert migrations.lire_version(conn) == migrations.SCHEMA_VERSION
        colonnes = {
            ligne["name"]
            for ligne in conn.execute("PRAGMA table_info(officine)").fetchall()
        }
        assert "cle_publique_console" in colonnes
        assert "cle_publique_publication_console" in colonnes
        ligne = conn.execute("SELECT * FROM officine").fetchone()
        assert ligne["nom"] == "Ancienne officine"
        assert ligne["ville"] == "Cotonou"
        assert ligne["cle_publique_console"] == ""
        assert ligne["cle_publique_publication_console"] == ""
    finally:
        conn.close()


def test_cle_officine_ne_contient_pas_de_cle_de_licence(client):
    """La clé privée est un secret local, pas la clé de licence."""
    cle = cles.charger_ou_creer_cle_privee()
    contenu = config.CHEMIN_CLE_OFFICINE.read_bytes()
    assert b"P360-" not in contenu
    assert len(cle.public_key().public_bytes_raw()) == 32


def test_interface_web_demande_la_cle_une_seconde_fois_sans_la_garder():
    html = (RACINE / "serveur" / "web" / "index.html").read_text(
        encoding="utf-8"
    )
    javascript = (RACINE / "serveur" / "web" / "app.js").read_text(
        encoding="utf-8"
    )

    assert 'id="formulaire-activation-licence"' in html
    assert 'id="l-cle-activation"' in html
    assert 'id="l-cle-activation" type="password"' in html
    assert 'id="l-activation-etat"' in html
    assert 'api("/officine/activation"' in javascript
    assert 'champ.value = ""' in javascript


def test_url_vide_console_non_configuree_sans_reseau(
    client, jeton, monkeypatch
):
    cle = console_parc.generer_cle()
    _preparer_identite_et_licence(cle)

    def refus(*_args, **_kwargs):
        raise AssertionError(
            "CONSOLE_URL vide : aucun client HTTP ne doit être créé."
        )

    monkeypatch.setattr(config, "CONSOLE_URL", "")
    monkeypatch.setattr(httpx, "Client", refus)

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )

    assert reponse.status_code == 409
    assert reponse.json() == {"detail": "Console non configurée."}


def test_console_injoignable_503(client, jeton, monkeypatch):
    cle = console_parc.generer_cle()
    _preparer_identite_et_licence(cle)
    monkeypatch.setattr(
        config, "CONSOLE_URL", f"http://127.0.0.1:{_port_libre()}"
    )

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )

    assert reponse.status_code == 503
    assert "injoignable" in reponse.json()["detail"]


def test_url_http_non_locale_refusee_sans_reseau(client, jeton, monkeypatch):
    cle = console_parc.generer_cle()
    _preparer_identite_et_licence(cle)

    def refus(*_args, **_kwargs):
        raise AssertionError("Une console distante sans HTTPS ne doit pas être contactée.")

    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.example.test")
    monkeypatch.setattr(httpx, "Client", refus)

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )

    assert reponse.status_code == 409
    assert "HTTPS" in reponse.json()["detail"]


def test_cle_saisie_differente_de_la_licence_locale_401(
    client, jeton, monkeypatch
):
    cle = console_parc.generer_cle()
    _preparer_identite_et_licence(cle)

    def refus(*_args, **_kwargs):
        raise AssertionError(
            "Une clé qui ne correspond pas à l'empreinte locale ne doit pas "
            "partir sur le réseau."
        )

    monkeypatch.setattr(config, "CONSOLE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(httpx, "Client", refus)

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": console_parc.generer_cle()},
    )

    assert reponse.status_code == 401
    assert reponse.json() == {"detail": "Clé refusée."}


def test_activation_sans_identite_ou_sans_licence_409(
    client, jeton, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(httpx, "Client", lambda *_a, **_k: pytest.fail("réseau"))

    sans_identite = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": console_parc.generer_cle()},
    )
    assert sans_identite.status_code == 409
    assert "identité" in sans_identite.json()["detail"]

    conn = base_donnees.connexion()
    try:
        officine.enregistrer_officine(
            conn, nom="Pharmacie Test", ville="Cotonou"
        )
    finally:
        conn.close()

    sans_licence = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": console_parc.generer_cle()},
    )
    assert sans_licence.status_code == 409
    assert "licence" in sans_licence.json()["detail"].lower()


def test_activation_heureuse_et_rejeu_idempotent(client, console, monkeypatch):
    _creer_compte("dr.activation")
    jeton = _connecter(client, "dr.activation")
    console_id, cle = _licence_console(console)
    monkeypatch.setattr(config, "CONSOLE_URL", console["url"])

    id_public_local = _preparer_identite_et_licence(cle)

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    cle_console = console_cles.cle_publique_base64(console["cle"])
    cle_publication = console_cles.cle_publique_publication_base64(console["publication"])
    assert corps == {
        "id_public": id_public_local,
        "statut": "active",
        "formule": "essai",
        "expire_le": "2027-11-12",
        "cle_publique_console": cle_console,
        "cle_publique_publication_console": cle_publication,
    }

    conn = base_donnees.connexion()
    try:
        identite = officine.lire_officine(conn)
        locale = licence.lire_licence(conn)
        assert identite["cle_publique_console"] == cle_console
        assert identite["cle_publique_publication_console"] == cle_publication
        assert identite["id_public"] == id_public_local
        assert locale["statut"] == "active"
        assert locale["formule"] == "essai"
        assert locale["expire_le"] == "2027-11-12"
        assert locale["verifiee_le"]
        actions = [
            ligne["action"]
            for ligne in conn.execute("SELECT action FROM journal").fetchall()
        ]
        assert "activation_licence" in actions
        assert cle not in "\n".join(
            valeur for _, valeur in _valeurs(conn)
        )
    finally:
        conn.close()

    conn_console = console_base.connexion(console["base"])
    try:
        lignes = conn_console.execute(
            "SELECT * FROM officines WHERE id_public = ?", (id_public_local,)
        ).fetchall()
        assert len(lignes) == 1
        assert lignes[0]["cle_publique"] == (
            cles.encoder_cle_publique(cles.cle_publique())
        )
        assert lignes[0]["nom"] == "Pharmacie Test"
        assert lignes[0]["ville"] == "Cotonou"
        assert lignes[0]["id_public"] != console_id
        licence_console = conn_console.execute(
            "SELECT * FROM licences WHERE cle_empreinte = ?",
            (console_parc.empreinte_cle(cle),),
        ).fetchone()
        assert licence_console is not None
        assert cle not in "\n".join(
            valeur for _, valeur in _valeurs(conn_console)
        )
    finally:
        conn_console.close()

    # Rejeu identique : même réponse, aucune deuxième officine.
    rejoue = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )
    assert rejoue.status_code == 200, rejoue.text
    assert rejoue.json() == corps

    conn_console = console_base.connexion(console["base"])
    try:
        assert (
            conn_console.execute(
                "SELECT COUNT(*) FROM officines WHERE id_public = ?",
                (id_public_local,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn_console.execute(
                "SELECT COUNT(*) FROM licences WHERE cle_empreinte = ?",
                (console_parc.empreinte_cle(cle),),
            ).fetchone()[0]
            == 1
        )
    finally:
        conn_console.close()


def test_cle_deja_liee_a_une_autre_cle_publique_409(
    client, console, monkeypatch
):
    _creer_compte("dr.conflit")
    jeton = _connecter(client, "dr.conflit")
    _, cle = _licence_console(console, nom="Pharmacie Conflit")
    monkeypatch.setattr(config, "CONSOLE_URL", console["url"])
    id_public_local = _preparer_identite_et_licence(cle)

    assert (
        client.post(
            "/api/officine/activation",
            headers=_entetes(jeton),
            json={"cle": cle},
        ).status_code
        == 200
    )

    autre_publique = console_cles.encoder_cle_publique(
        Ed25519PrivateKey.generate().public_key()
    )
    conflit = httpx.post(
        f"{console['url']}/api/activation",
        json={
            "cle_licence": cle,
            "cle_publique": autre_publique,
            "id_public": id_public_local,
            "nom": "Pharmacie Conflit",
            "ville": "Cotonou",
        },
        timeout=5,
    )

    assert conflit.status_code == 409
    assert conflit.json() == {"detail": "Clé refusée."}

    conn_console = console_base.connexion(console["base"])
    try:
        ligne = conn_console.execute(
            "SELECT cle_publique FROM officines WHERE id_public = ?",
            (id_public_local,),
        ).fetchone()
        assert ligne["cle_publique"] == cles.encoder_cle_publique(
            cles.cle_publique()
        )
    finally:
        conn_console.close()


def test_rejeu_ne_remplace_pas_la_cle_console_deja_epinglee(
    client, jeton, monkeypatch
):
    cle = console_parc.generer_cle()
    id_public = _preparer_identite_et_licence(cle)
    cle_epinglee = console_cles.encoder_cle_publique(
        Ed25519PrivateKey.generate().public_key()
    )
    cle_differente = console_cles.encoder_cle_publique(
        Ed25519PrivateKey.generate().public_key()
    )
    conn = base_donnees.connexion()
    try:
        conn.execute(
            "UPDATE officine SET cle_publique_console = ? WHERE id = 1",
            (cle_epinglee,),
        )
        conn.commit()
    finally:
        conn.close()

    class ReponseFausse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "id_public": id_public,
                "statut": "active",
                "formule": "essai",
                "expire_le": "2027-11-12",
                "cle_publique_console": cle_differente,
                "cle_publique_publication_console": console_cles.cle_publique_publication_base64(),
            }

    class ClientFaux:
        def __init__(self, **_options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_options):
            return ReponseFausse()

    monkeypatch.setattr(config, "CONSOLE_URL", "https://console.example.test")
    monkeypatch.setattr(activation.httpx, "Client", ClientFaux)

    reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )

    assert reponse.status_code == 502
    assert "a changé" in reponse.json()["detail"]
    conn = base_donnees.connexion()
    try:
        assert (
            conn.execute(
                "SELECT cle_publique_console FROM officine WHERE id = 1"
            ).fetchone()[0]
            == cle_epinglee
        )
        assert licence.lire_licence(conn)["statut"] == "en_attente"
    finally:
        conn.close()


def test_vente_possible_avant_et_apres_activation(client, console, monkeypatch):
    _creer_compte("dr.vente")
    jeton = _connecter(client, "dr.vente")
    _, cle = _licence_console(console, nom="Pharmacie Vente")
    monkeypatch.setattr(config, "CONSOLE_URL", console["url"])
    _preparer_identite_et_licence(cle)

    article = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={
            "code": "CIP-ACTIVATION",
            "nom": "Paracétamol",
            "dosage": "500 mg",
            "forme": "comprimé",
            "prix_achat_min": 150,
            "prix_vente_min": 300,
            "stock": 10,
            "seuil_alerte": 5,
        },
    )
    assert article.status_code == 201, article.text
    medicament_id = article.json()["id"]

    avant = client.post(
        "/api/ventes",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament_id, "quantite": 1}]},
    )
    assert avant.status_code == 201, avant.text

    activation_reponse = client.post(
        "/api/officine/activation",
        headers=_entetes(jeton),
        json={"cle": cle},
    )
    assert activation_reponse.status_code == 200, activation_reponse.text

    apres = client.post(
        "/api/ventes",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament_id, "quantite": 1}]},
    )
    assert apres.status_code == 201, apres.text
    assert apres.json()["total_min"] == 300
