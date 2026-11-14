"""Licence échue, suspendue ou trop ancienne — SA-20 (issue #71).

Une licence qui n'autorise plus la caisse empêche les **nouvelles ventes**,
jamais la lecture du stock, la sauvegarde ni la connexion. Sans console
configurée (`PHARMACIE_CONSOLE_URL` vide), rien ne change : c'est le
comportement historique des tests.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from serveur.core import (
    base_donnees,
    config,
    horloge,
    licence,
    officine,
    sauvegardes,
    securite,
    stock,
)
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Client de test sur une base temporaire, sans console par défaut."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "pharmacie.db")
    monkeypatch.setattr(
        config, "CHEMIN_CLE_OFFICINE", tmp_path / "cles" / "officine.key"
    )
    monkeypatch.setattr(config, "CONSOLE_URL", "")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def compte(client) -> dict:
    """Un pharmacien connecté et son identifiant local."""
    conn = base_donnees.connexion()
    try:
        utilisateur_id = securite.creer_utilisateur(
            conn, "dr.licence", "motdepasse123", "pharmacien"
        )
        officine.enregistrer_officine(
            conn, nom="Pharmacie Licence", ville="Cotonou",
            utilisateur_id=utilisateur_id,
        )
    finally:
        conn.close()

    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.licence", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return {"id": utilisateur_id, "jeton": reponse.json()["jeton"]}


@pytest.fixture
def produit(compte) -> int:
    """Un produit prêt à être vendu."""
    conn = base_donnees.connexion()
    try:
        return stock.ajouter_medicament(
            conn,
            code="LIC-001",
            nom="Produit Licence",
            prix_vente_min=500,
            stock=10,
            seuil_alerte=2,
            utilisateur_id=compte["id"],
        )
    finally:
        conn.close()


def _entetes(compte: dict) -> dict:
    return {"Authorization": f"Bearer {compte['jeton']}"}


def _ecrire_licence(
    *,
    statut: str,
    expire_le: str = "",
    verifiee_le: str = "",
) -> None:
    """Pose la ligne unique de licence locale, comme le ferait l'activation."""
    conn = base_donnees.connexion()
    try:
        conn.execute(
            "INSERT INTO licence_locale "
            "(id, empreinte, apercu, formule, expire_le, statut, verifiee_le) "
            "VALUES (1, 'empreinte-de-test', 'ABCD', 'essai', ?, ?, ?)",
            (expire_le, statut, verifiee_le),
        )
        conn.commit()
    finally:
        conn.close()


def _aujourd_hui() -> date:
    return date.fromisoformat(horloge.date_porto_novo())


def _maintenant_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _vendre(client, compte: dict, produit_id: int):
    return client.post(
        "/api/ventes",
        headers=_entetes(compte),
        json={"lignes": [{"medicament_id": produit_id, "quantite": 1}]},
    )


def _compter(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- Les cas d'acceptation du ticket ---------------------------------------


def test_url_vide_et_licence_absente_vente_201(client, compte, produit):
    reponse = _vendre(client, compte, produit)
    assert reponse.status_code == 201, reponse.text


def test_en_attente_et_url_vide_vente_201(client, compte, produit):
    _ecrire_licence(statut="en_attente")
    reponse = _vendre(client, compte, produit)
    assert reponse.status_code == 201, reponse.text


def test_en_attente_console_muette_avant_activation_vente_201(
    client, compte, produit, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console-muette.test")
    _ecrire_licence(statut="en_attente")
    reponse = _vendre(client, compte, produit)
    assert reponse.status_code == 201, reponse.text


def test_expire_le_hier_refuse_la_vente_mais_pas_la_lecture_ni_la_sauvegarde(
    client, compte, produit, monkeypatch, tmp_path
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    hier = (_aujourd_hui() - timedelta(days=1)).isoformat()
    _ecrire_licence(
        statut="active", expire_le=hier, verifiee_le=_maintenant_utc()
    )

    vente = _vendre(client, compte, produit)
    assert vente.status_code == 403, vente.text
    assert "licence" in vente.json()["detail"].lower()

    # La lecture du stock reste ouverte : le pharmacien doit pouvoir travailler.
    stock_lu = client.get("/api/medicaments", headers=_entetes(compte))
    assert stock_lu.status_code == 200, stock_lu.text

    # La sauvegarde reste possible : aucune donnée n'est perdue.
    fichier = tmp_path / "sauvegarde.db"
    fichier.write_bytes(b"sqlite")
    conn = base_donnees.connexion()
    try:
        evenement = sauvegardes.enregistrer_evenement(
            conn, fichier=fichier, succes=True, utilisateur_id=compte["id"]
        )
    finally:
        conn.close()
    assert evenement["succes"] == 1


def test_le_jour_dexpiration_refuse_deja_la_vente(
    client, compte, produit, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    _ecrire_licence(
        statut="active",
        expire_le=_aujourd_hui().isoformat(),
        verifiee_le=_maintenant_utc(),
    )
    assert _vendre(client, compte, produit).status_code == 403


def test_suspendue_refuse_la_vente(client, compte, produit, monkeypatch):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    _ecrire_licence(
        statut="suspendue",
        expire_le="2099-12-31",
        verifiee_le=_maintenant_utc(),
    )
    reponse = _vendre(client, compte, produit)
    assert reponse.status_code == 403, reponse.text
    assert "suspendue" in reponse.json()["detail"].lower()


def test_grace_15_jours_sans_contact_refuse_la_vente(
    client, compte, produit, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    il_y_a_15_jours = (
        datetime.now(timezone.utc) - timedelta(days=15)
    ).strftime("%Y-%m-%d %H:%M:%S")
    _ecrire_licence(
        statut="active",
        expire_le="2099-12-31",
        verifiee_le=il_y_a_15_jours,
    )
    reponse = _vendre(client, compte, produit)
    assert reponse.status_code == 403, reponse.text
    assert "console" in reponse.json()["detail"].lower()


def test_grace_13_jours_sans_contact_accepte_encore_la_vente(
    client, compte, produit, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    il_y_a_13_jours = (
        datetime.now(timezone.utc) - timedelta(days=13)
    ).strftime("%Y-%m-%d %H:%M:%S")
    _ecrire_licence(
        statut="active",
        expire_le="2099-12-31",
        verifiee_le=il_y_a_13_jours,
    )
    assert _vendre(client, compte, produit).status_code == 201


def test_licence_active_expiree_mais_url_vide_ne_bloque_pas(
    client, compte, produit
):
    _ecrire_licence(
        statut="active",
        expire_le="2000-01-01",
        verifiee_le="2000-01-01 00:00:00",
    )
    assert _vendre(client, compte, produit).status_code == 201


def test_un_refus_n_ecrit_ni_vente_ni_journal_ni_stock(
    client, compte, produit, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    _ecrire_licence(
        statut="suspendue",
        expire_le="2099-12-31",
        verifiee_le=_maintenant_utc(),
    )

    conn = base_donnees.connexion()
    try:
        avant = {
            "ventes": _compter(conn, "ventes"),
            "journal": _compter(conn, "journal"),
            "stock": stock.obtenir_medicament(conn, produit)["stock"],
        }
    finally:
        conn.close()

    assert _vendre(client, compte, produit).status_code == 403

    conn = base_donnees.connexion()
    try:
        apres = {
            "ventes": _compter(conn, "ventes"),
            "journal": _compter(conn, "journal"),
            "stock": stock.obtenir_medicament(conn, produit)["stock"],
        }
    finally:
        conn.close()
    assert apres == avant


# --- Bandeau 7 jours avant l'expiration ------------------------------------


def test_sante_authentifiee_annonce_les_sept_derniers_jours(
    client, compte, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    dans_7_jours = (_aujourd_hui() + timedelta(days=7)).isoformat()
    _ecrire_licence(
        statut="active",
        expire_le=dans_7_jours,
        verifiee_le=_maintenant_utc(),
    )

    reponse = client.get("/api/officine/sante", headers=_entetes(compte))
    assert reponse.status_code == 200, reponse.text
    etat = reponse.json()["licence"]
    assert etat["statut"] == "active"
    assert etat["expire_le"] == dans_7_jours
    assert etat["jours_restants"] == 7
    assert "expire" in etat["avertissement"].lower()
    assert dans_7_jours in etat["avertissement"]


def test_sante_authentifiee_sans_avertissement_loin_de_lexpiration(
    client, compte, monkeypatch
):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    dans_30_jours = (_aujourd_hui() + timedelta(days=30)).isoformat()
    _ecrire_licence(
        statut="active",
        expire_le=dans_30_jours,
        verifiee_le=_maintenant_utc(),
    )

    reponse = client.get("/api/officine/sante", headers=_entetes(compte))
    assert reponse.status_code == 200, reponse.text
    etat = reponse.json()["licence"]
    assert etat["jours_restants"] == 30
    assert etat["avertissement"] == ""


# --- La règle elle-même, testée sans passer par HTTP ------------------------


def test_regle_vente_autorisee_par_defaut_sans_licence(conn):
    assert licence.vente_autorisee(conn) is True


def test_regle_vente_refusee_si_licence_suspendue(conn, monkeypatch):
    monkeypatch.setattr(config, "CONSOLE_URL", "http://console.test")
    conn.execute(
        "INSERT INTO licence_locale "
        "(id, empreinte, apercu, formule, expire_le, statut, verifiee_le) "
        "VALUES (1, 'empreinte-de-test', 'ABCD', 'essai', '2099-12-31', "
        "'suspendue', ?)",
        (_maintenant_utc(),),
    )
    conn.commit()
    assert licence.vente_autorisee(conn) is False
