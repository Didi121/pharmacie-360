"""Copie filtrée du journal d'audit vers la console — SA-11 (issue #62).

Seules les actions de la liste blanche du plan §8.1 partent. Les actions
métier (vente, client, prix, registre…) ne créent aucune ligne de file.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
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
    securite,
)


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
    with TestClient(console_main.app) as _:
        pass
    return console_main.app


@pytest.fixture
def console_client(console_app):
    """Client factice qui route les requêtes vers la console en mémoire."""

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
def conn(tmp_path, monkeypatch):
    """Connexion serveur sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "pharmacie.db")
    monkeypatch.setattr(
        config, "CHEMIN_CLE_OFFICINE", tmp_path / "officine.key"
    )
    monkeypatch.setattr(config, "CONSOLE_URL", "http://testconsole")
    base_donnees.initialiser_base()
    connexion = base_donnees.connexion()
    yield connexion
    connexion.close()


def _preparer_console(
    conn_console: sqlite3.Connection, cle_publique_officine: str, id_public: str
) -> None:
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
    officine.enregistrer_officine(
        conn, nom="Pharmacie Test", ville="Cotonou"
    )
    conn.execute(
        "UPDATE officine SET id_public = ? WHERE id = 1", (id_public,)
    )
    conn.execute(
        "UPDATE officine SET cle_publique_console = ? WHERE id = 1",
        (cle_publique_console,),
    )
    conn.commit()


def _licence_active(conn: sqlite3.Connection) -> None:
    licence.enregistrer_licence(conn, "P360-ABCD-EFGH-JKLM")
    conn.execute(
        "UPDATE licence_locale SET statut = 'active', "
        "expire_le = '2099-12-31' WHERE id = 1"
    )
    conn.commit()


def test_empiler_audit_ne_prend_que_la_liste_blanche(conn):
    """Seules les actions de la liste blanche sont empilées."""
    securite.creer_utilisateur(conn, "dr.audit", "motdepasse123", "pharmacien")
    utilisateur_id = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.audit'"
    ).fetchone()["id"]

    # Deux actions de la liste blanche, une action métier hors liste.
    securite.journaliser(conn, utilisateur_id, "connexion", "Connexion OK")
    securite.journaliser(conn, utilisateur_id, "changement_mot_de_passe", "")
    securite.journaliser(conn, utilisateur_id, "vente", "Vente de 2 articles")

    empilees = file_remontee.empiler_audit(conn)
    assert empilees == 2

    actions = {
        json.loads(ligne["charge_json"])["action"]
        for ligne in conn.execute("SELECT charge_json FROM file_remontee")
    }
    assert actions == {"connexion", "changement_mot_de_passe"}

    # Les lignes blanches sont marquées "en_file", la vente reste vide.
    assert conn.execute(
        "SELECT COUNT(*) FROM journal WHERE action IN (?, ?) AND remonte_le = 'en_file'",
        ("connexion", "changement_mot_de_passe"),
    ).fetchone()[0] == 2
    assert conn.execute(
        "SELECT remonte_le FROM journal WHERE action = 'vente'"
    ).fetchone()["remonte_le"] == ""


def test_empiler_audit_est_idempotent(conn):
    """Une deuxième passe n'empile pas deux fois la même ligne de journal."""
    securite.creer_utilisateur(conn, "dr.audit", "motdepasse123", "pharmacien")
    utilisateur_id = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.audit'"
    ).fetchone()["id"]
    securite.journaliser(conn, utilisateur_id, "connexion", "Connexion OK")

    assert file_remontee.empiler_audit(conn) == 1
    assert file_remontee.empiler_audit(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM file_remontee").fetchone()[0] == 1


def test_envoi_audit_marque_le_journal_et_cree_copie_console(
    conn, console_app, console_client, monkeypatch
):
    monkeypatch.setattr(
        file_remontee, "httpx", type("H", (), {"Client": console_client})
    )

    id_public = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    cle_publique_console = console_cles.cle_publique_base64()
    cle_privee_officine = cles.charger_ou_creer_cle_privee()
    cle_publique_officine = cles.encoder_cle_publique(
        cle_privee_officine.public_key()
    )

    cc = console_base.connexion()
    try:
        _preparer_console(cc, cle_publique_officine, id_public)
    finally:
        cc.close()

    _preparer_officine_locale(conn, id_public, cle_publique_console)
    _licence_active(conn)

    securite.creer_utilisateur(conn, "dr.audit", "motdepasse123", "pharmacien")
    utilisateur_id = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.audit'"
    ).fetchone()["id"]
    securite.journaliser(conn, utilisateur_id, "connexion", "Connexion OK")

    empilees = file_remontee.empiler_audit(conn)
    assert empilees >= 1
    resultat = file_remontee.envoyer_file(conn)
    assert resultat["envoyees"] == empilees

    remonte_le = conn.execute(
        "SELECT remonte_le FROM journal WHERE action = 'connexion'"
    ).fetchone()["remonte_le"]
    assert remonte_le != "" and remonte_le != "en_file"

    cc = console_base.connexion()
    try:
        copies = cc.execute("SELECT * FROM copies_journal").fetchall()
        assert len(copies) == empilees
        connexion_copie = next(
            (c for c in copies if c["action"] == "connexion"), None
        )
        assert connexion_copie is not None
        assert connexion_copie["auteur"] == "dr.audit"
        assert connexion_copie["details"] == "Connexion OK"
    finally:
        cc.close()


def test_registre_controles_ne_part_pas_dans_la_file(conn):
    """Le module de remontée ne lit jamais le registre des stupéfiants."""
    # On n'importe pas le registre : aucune action liée au registre ne peut
    # être empilée par empiler_audit().
    assert "registre" not in file_remontee.LISTE_BLANCHE_AUDIT

    securite.creer_utilisateur(conn, "dr.audit", "motdepasse123", "pharmacien")
    utilisateur_id = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.audit'"
    ).fetchone()["id"]
    securite.journaliser(conn, utilisateur_id, "vente", "Vente de stupéfiants")
    file_remontee.empiler_audit(conn)
    assert conn.execute("SELECT COUNT(*) FROM file_remontee").fetchone()[0] == 0


def test_journal_reste_append_only(conn):
    """Même avec la colonne remonte_le, on ne peut pas modifier une ligne d'audit."""
    securite.creer_utilisateur(conn, "dr.audit", "motdepasse123", "pharmacien")
    utilisateur_id = conn.execute(
        "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'dr.audit'"
    ).fetchone()["id"]
    securite.journaliser(conn, utilisateur_id, "connexion", "Connexion OK")

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "UPDATE journal SET details = 'modifie' WHERE action = 'connexion'"
        )
