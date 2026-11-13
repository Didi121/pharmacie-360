"""Écran console : parc d'officines et dernières remontées — SA-12 (issue #63).

L'opérateur voit uniquement le technique : nom, version, âge de la dernière
santé, dernière sauvegarde, statut de licence, copies d'audit. Aucun prix,
aucun client, aucun patient, aucun registre.
"""
from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from console import base_donnees, parc, securite


def _operateur(client: TestClient, conn: sqlite3.Connection) -> str:
    securite.creer_operateur(conn, "admin", "motdepasse123")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "admin", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _officine(conn: sqlite3.Connection, id_public: str, nom: str):
    officine_id = parc.creer_officine(conn, id_public, nom, "Cotonou")
    parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2099-12-31",
        operateur="admin",
    )
    return officine_id


def test_liste_sans_jeton_renvoie_401(client):
    assert client.get("/api/officines").status_code == 401


def test_liste_affiche_deux_officines_isolees(client, conn):
    jeton = _operateur(client, conn)
    _officine(conn, "11111111-1111-4111-8111-111111111111", "Pharmacie A")
    _officine(conn, "22222222-2222-4222-8222-222222222222", "Pharmacie B")

    # Copies d'audit pour la première officine uniquement.
    conn.execute(
        "INSERT INTO copies_journal (officine_id, journal_id, auteur, action, details) "
        "VALUES (?, 1, 'dr.a', 'connexion', 'Connexion A')",
        (1,),
    )
    conn.commit()

    reponse = client.get(
        "/api/officines", headers={"Authorization": f"Bearer {jeton}"}
    )
    assert reponse.status_code == 200, reponse.text
    resultat = reponse.json()
    assert len(resultat) == 2
    assert {item["nom"] for item in resultat} == {"Pharmacie A", "Pharmacie B"}

    a = next(
        item
        for item in resultat
        if item["id_public"] == "11111111-1111-4111-8111-111111111111"
    )
    b = next(
        item
        for item in resultat
        if item["id_public"] == "22222222-2222-4222-8222-222222222222"
    )
    assert a["licence"]["statut"] == "active"
    assert a["nb_copies_journal"] == 1
    assert b["nb_copies_journal"] == 0


def test_reponse_ne_contient_pas_de_donnees_interdites(client, conn):
    jeton = _operateur(client, conn)
    _officine(conn, "33333333-3333-4333-8333-333333333333", "Pharmacie Secrète")

    reponse = client.get(
        "/api/officines", headers={"Authorization": f"Bearer {jeton}"}
    )
    texte = reponse.text.lower()
    for interdit in ("prix", "client", "patient", "registre", "motdepasse"):
        assert interdit not in texte


def test_detail_officine_inclut_copies_journal_isolees(client, conn):
    jeton = _operateur(client, conn)
    _officine(conn, "44444444-4444-4444-8444-444444444444", "Pharmacie C")
    _officine(conn, "55555555-5555-4555-8555-555555555555", "Pharmacie D")
    conn.execute(
        "INSERT INTO copies_journal (officine_id, journal_id, auteur, action, details) "
        "VALUES (?, 10, 'dr.c', 'connexion', 'Connexion C')",
        (1,),
    )
    conn.execute(
        "INSERT INTO copies_journal (officine_id, journal_id, auteur, action, details) "
        "VALUES (?, 20, 'dr.d', 'connexion', 'Connexion D')",
        (2,),
    )
    conn.commit()

    detail_c = client.get(
        "/api/officines/44444444-4444-4444-8444-444444444444",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert detail_c.status_code == 200, detail_c.text
    corps_c = detail_c.json()
    assert len(corps_c["copies_journal"]) == 1
    assert corps_c["copies_journal"][0]["journal_id"] == 10
    assert "Connexion D" not in detail_c.text


def test_parc_affiche_la_derniere_mise_a_jour(client, conn):
    jeton = _operateur(client, conn)
    officine_id = _officine(
        conn, "66666666-6666-4666-8666-666666666666", "Pharmacie Mise à jour"
    )
    conn.execute(
        "INSERT INTO deploiements "
        "(officine_id, cle_idempotence, version, statut, code) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            officine_id,
            "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
            "0.99.0",
            "retour_arriere",
            "sante_echouee",
        ),
    )
    conn.commit()

    reponse = client.get(
        "/api/officines",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert reponse.status_code == 200, reponse.text
    mise_a_jour = reponse.json()[0]["derniere_mise_a_jour"]
    assert mise_a_jour["version"] == "0.99.0"
    assert mise_a_jour["statut"] == "retour_arriere"
    assert mise_a_jour["code"] == "sante_echouee"
