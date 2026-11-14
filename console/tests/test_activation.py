"""Activation d'une officine par sa clé de licence — SA-09 (issue #60).

L'activation est la seule route non signée : elle est protégée par TLS, par la
clé de licence et par une limite de 5 échecs par adresse en 15 minutes. La clé
de licence ne doit jamais apparaître en clair dans la base ni dans le journal.
"""
from __future__ import annotations

from types import SimpleNamespace
import sqlite3
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from console import activation, base_donnees, cles, limites, parc

MESSAGE_REFUS = "Clé refusée."


@pytest.fixture(autouse=True)
def _vider_limites():
    """Le compteur d'échecs est global : on le remet à zéro entre les tests."""
    limites._ECHECS.clear()
    yield
    limites._ECHECS.clear()


def _officine_avec_licence(
    conn: sqlite3.Connection,
    *,
    id_public: str | None = None,
    nom: str = "Pharmacie Test",
    ville: str = "Cotonou",
) -> tuple[str, str, int]:
    """Crée une officine et une licence ; renvoie (id_public, clé, id local)."""
    id_public = id_public or str(uuid.uuid4())
    officine_id = parc.creer_officine(conn, id_public, nom, ville)
    _, cle = parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2027-11-12",
        operateur="admin",
    )
    return id_public, cle, officine_id


def _cle_publique() -> str:
    return cles.encoder_cle_publique(Ed25519PrivateKey.generate().public_key())


def _corps(
    cle: str,
    cle_publique: str,
    id_public: str,
    *,
    nom: str = "Pharmacie du Marché",
    ville: str = "Cotonou",
) -> dict:
    return {
        "cle_licence": cle,
        "cle_publique": cle_publique,
        "id_public": id_public,
        "nom": nom,
        "ville": ville,
    }


def _valeurs(conn: sqlite3.Connection):
    """Toutes les valeurs texte de la base, table par table."""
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


def test_activation_heureuse_epingle_la_cle_et_la_reponse(client, conn):
    ancien_id, cle, officine_id = _officine_avec_licence(
        conn, nom="Ancien nom", ville="Porto-Novo"
    )
    nouveau_id = str(uuid.uuid4())
    publique = _cle_publique()

    reponse = client.post(
        "/api/activation",
        json=_corps(
            cle,
            publique,
            nouveau_id,
            nom="Pharmacie du Marché",
            ville="Cotonou",
        ),
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["id_public"] == nouveau_id
    assert corps["statut"] == "active"
    assert corps["formule"] == "essai"
    assert corps["expire_le"] == "2027-11-12"
    assert corps["cle_publique_console"] == cles.cle_publique_base64()

    officine = conn.execute(
        "SELECT * FROM officines WHERE id = ?", (officine_id,)
    ).fetchone()
    assert officine["id_public"] == nouveau_id
    assert officine["cle_publique"] == publique
    assert officine["nom"] == "Pharmacie du Marché"
    assert officine["ville"] == "Cotonou"

    licence = conn.execute("SELECT * FROM licences").fetchone()
    assert licence["cle_empreinte"] == parc.empreinte_cle(cle)
    # Ni la clé en clair, ni une deuxième officine.
    assert cle not in "\n".join(valeur for _, valeur in _valeurs(conn))
    assert conn.execute("SELECT COUNT(*) FROM officines").fetchone()[0] == 1
    assert ancien_id != nouveau_id


def test_rejeu_identique_ne_cree_pas_une_deuxieme_officine(client, conn):
    id_public, cle, officine_id = _officine_avec_licence(conn)
    corps = _corps(cle, _cle_publique(), id_public)

    premier = client.post("/api/activation", json=corps)
    second = client.post("/api/activation", json=corps)

    assert premier.status_code == 200, premier.text
    assert second.status_code == 200, second.text
    assert second.json() == premier.json()
    assert conn.execute("SELECT COUNT(*) FROM officines").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM licences").fetchone()[0] == 1
    assert (
        conn.execute(
            "SELECT cle_publique FROM officines WHERE id = ?", (officine_id,)
        ).fetchone()[0]
        == corps["cle_publique"]
    )


def test_activation_accepte_nom_et_ville_jusqua_128_caracteres(client, conn):
    id_public, cle, _ = _officine_avec_licence(conn)
    nom = "N" * 128
    ville = "V" * 128

    reponse = client.post(
        "/api/activation",
        json=_corps(cle, _cle_publique(), id_public, nom=nom, ville=ville),
    )

    assert reponse.status_code == 200, reponse.text
    ligne = conn.execute(
        "SELECT nom, ville FROM officines WHERE id_public = ?", (id_public,)
    ).fetchone()
    assert ligne["nom"] == nom
    assert ligne["ville"] == ville


def test_mauvaise_cle_401_message_unique(client, conn):
    id_public, _, _ = _officine_avec_licence(conn)

    reponse = client.post(
        "/api/activation",
        json=_corps(parc.generer_cle(), _cle_publique(), id_public),
    )

    assert reponse.status_code == 401
    assert reponse.json() == {"detail": MESSAGE_REFUS}
    assert (
        conn.execute("SELECT cle_publique FROM officines").fetchone()[0] == ""
    )


def test_cle_mal_formee_401_message_unique(client, conn):
    id_public, _, _ = _officine_avec_licence(conn)

    reponse = client.post(
        "/api/activation",
        json=_corps("PAS-UNE-CLE", _cle_publique(), id_public),
    )

    assert reponse.status_code == 401
    assert reponse.json() == {"detail": MESSAGE_REFUS}


def test_cle_publique_invalide_401_message_unique(client, conn):
    id_public, cle, _ = _officine_avec_licence(conn)

    reponse = client.post(
        "/api/activation",
        json=_corps(cle, "pas-une-cle-publique", id_public),
    )

    assert reponse.status_code == 401
    assert reponse.json() == {"detail": MESSAGE_REFUS}


def test_cle_deja_liee_a_une_autre_cle_publique_409(client, conn):
    id_public, cle, officine_id = _officine_avec_licence(conn)
    premiere = _cle_publique()

    assert (
        client.post(
            "/api/activation", json=_corps(cle, premiere, id_public)
        ).status_code
        == 200
    )

    autre = _cle_publique()
    conflit = client.post(
        "/api/activation", json=_corps(cle, autre, id_public)
    )

    assert conflit.status_code == 409
    assert conflit.json() == {"detail": MESSAGE_REFUS}
    assert (
        conn.execute(
            "SELECT cle_publique FROM officines WHERE id = ?", (officine_id,)
        ).fetchone()[0]
        == premiere
    )


def test_cinq_echecs_bloquent_les_tentatives_suivantes(client, conn):
    id_public, cle, _ = _officine_avec_licence(conn)

    for _ in range(5):
        refus = client.post(
            "/api/activation",
            json=_corps(parc.generer_cle(), _cle_publique(), id_public),
        )
        assert refus.status_code == 401

    # Même avec la bonne clé, l'adresse est bloquée dans la fenêtre.
    bloque = client.post(
        "/api/activation",
        json=_corps(cle, _cle_publique(), id_public),
    )
    assert bloque.status_code == 429
    assert "Trop de tentatives" in bloque.json()["detail"]


def test_un_succes_reinitialise_le_compteur(client, conn):
    id_public, cle, _ = _officine_avec_licence(conn)

    for _ in range(4):
        assert (
            client.post(
                "/api/activation",
                json=_corps(parc.generer_cle(), _cle_publique(), id_public),
            ).status_code
            == 401
        )

    assert (
        client.post(
            "/api/activation", json=_corps(cle, _cle_publique(), id_public)
        ).status_code
        == 200
    )

    for _ in range(4):
        assert (
            client.post(
                "/api/activation",
                json=_corps(parc.generer_cle(), _cle_publique(), id_public),
            ).status_code
            == 401
        )

    # Le succès précédent a remis le compteur à zéro : pas encore de 429.
    assert (
        client.post(
            "/api/activation",
            json=_corps(parc.generer_cle(), _cle_publique(), id_public),
        ).status_code
        == 401
    )


def test_la_limite_oublie_les_echecs_apres_quinze_minutes(monkeypatch):
    maintenant = [1_700_000_000.0]
    monkeypatch.setattr(
        limites, "time", SimpleNamespace(time=lambda: maintenant[0])
    )
    for _ in range(5):
        limites.enregistrer_echec("127.0.0.1")
    assert limites.trop_de_tentatives("127.0.0.1")

    maintenant[0] += 15 * 60

    assert not limites.trop_de_tentatives("127.0.0.1")


def test_migration_v3_vers_v4_ajoute_la_ville(tmp_path):
    chemin = tmp_path / "console-v3.db"
    conn = sqlite3.connect(str(chemin))
    try:
        conn.executescript(
            """
            CREATE TABLE officines (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                id_public    TEXT NOT NULL UNIQUE,
                nom          TEXT NOT NULL,
                cle_publique TEXT NOT NULL DEFAULT '',
                cree_le      TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO officines (id_public, nom, cle_publique)
            VALUES ('11111111-1111-4111-8111-111111111111',
                    'Déjà là', 'a2V5');
            PRAGMA user_version = 3;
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
        assert "ville" in colonnes
        ligne = conn.execute("SELECT * FROM officines").fetchone()
        assert ligne["nom"] == "Déjà là"
        assert ligne["ville"] == ""
        assert ligne["cle_publique"] == "a2V5"
        tables = {
            ligne["name"]
            for ligne in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "remontees" in tables
        assert "copies_journal" in tables
        assert "paquets" in tables
        assert "deploiements" in tables
    finally:
        conn.close()


def test_la_cle_de_licence_n_est_jamais_journalisee(client, conn):
    id_public, cle, _ = _officine_avec_licence(conn)
    assert (
        client.post(
            "/api/activation", json=_corps(cle, _cle_publique(), id_public)
        ).status_code
        == 200
    )

    journal = conn.execute("SELECT * FROM journal_console").fetchall()
    assert cle not in "\n".join(
        str(valeur) for ligne in journal for valeur in tuple(ligne)
    )
