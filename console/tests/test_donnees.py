"""Parc de la console : officines, licences et journal — SA-07 (issue #58).

La console garde le parc (officines, licences) et un journal append-only. La
clé de licence n'est affichée qu'une fois ; seule son empreinte SHA-256 reste
en base.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from console import base_donnees, parc

RACINE = Path(__file__).resolve().parents[2]
SECRET_TEST = "console-secret-de-test-32-caracteres-minimum"


def _officine(conn, nom: str = "Pharmacie Test") -> int:
    return parc.creer_officine(conn, str(uuid.uuid4()), nom)


def test_liste_des_officines_vide_au_debut(client, conn):
    assert parc.lister_officines(conn) == []


def test_creation_et_liste_des_officines(client, conn):
    id_public = str(uuid.uuid4())
    identifiant = parc.creer_officine(
        conn, id_public, "Pharmacie du Marché", "Cotonou"
    )

    lignes = parc.lister_officines(conn)
    assert len(lignes) == 1
    assert lignes[0]["id"] == identifiant
    assert lignes[0]["id_public"] == id_public
    assert lignes[0]["nom"] == "Pharmacie du Marché"
    assert lignes[0]["ville"] == "Cotonou"
    # Aucune donnée métier de la caisse ne doit apparaître.
    assert "prix" not in lignes[0]
    assert "ventes" not in lignes[0]


def test_cle_de_licence_empreinte_et_apercu(client, conn):
    officine_id = _officine(conn)

    licence_id, cle = parc.emettre_licence(
        conn,
        officine_id,
        formule="essai",
        expire_le="2027-11-12",
        operateur="admin",
    )

    assert cle.startswith("P360-")
    assert len(cle) == 19
    ligne = conn.execute(
        "SELECT * FROM licences WHERE id = ?", (licence_id,)
    ).fetchone()
    assert ligne is not None
    assert ligne["officine_id"] == officine_id
    assert ligne["cle_empreinte"] == hashlib.sha256(cle.encode("utf-8")).hexdigest()
    assert ligne["cle_apercu"] == cle[-4:]
    assert ligne["formule"] == "essai"
    assert ligne["expire_le"] == "2027-11-12"
    assert ligne["statut"] == "active"
    # La clé en clair n'est dans aucune colonne de la base.
    assert cle not in " ".join(str(valeur) for valeur in tuple(ligne))


def test_deux_licences_ont_des_empreintes_differentes(client, conn):
    officine_id = _officine(conn)

    _, cle_1 = parc.emettre_licence(
        conn, officine_id, formule="essai", expire_le="2027-11-12", operateur="admin"
    )
    _, cle_2 = parc.emettre_licence(
        conn, officine_id, formule="annuelle", expire_le="2028-11-12", operateur="admin"
    )

    assert cle_1 != cle_2
    empreintes = {
        ligne["cle_empreinte"]
        for ligne in conn.execute("SELECT cle_empreinte FROM licences").fetchall()
    }
    assert len(empreintes) == 2


def test_journal_console_est_append_only(client, conn):
    parc.journaliser(
        conn,
        operateur="admin",
        action="emission_licence",
        cible="licence:1",
        details="Licence émise pour l'officine 1.",
    )
    assert conn.execute("SELECT COUNT(*) FROM journal_console").fetchone()[0] == 1

    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE journal_console SET action = 'falsifiee'")
    conn.rollback()

    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM journal_console")
    conn.rollback()

    assert conn.execute("SELECT COUNT(*) FROM journal_console").fetchone()[0] == 1


def test_schema_sans_tables_ni_colonnes_metier(client, conn):
    tables = {
        ligne["name"]
        for ligne in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    assert {"operateurs", "officines", "licences", "journal_console"} <= tables
    assert not ({"ventes", "clients", "registre_controles"} & tables)

    for table in tables:
        if table.startswith("sqlite_"):
            continue
        colonnes = {
            ligne["name"]
            for ligne in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        assert not any("prix" in colonne for colonne in colonnes), (table, colonnes)


def test_aucun_nom_dofficine_privilegie_dans_le_code():
    """Aucun branchement sur le nom ou l'identifiant d'une officine réelle."""
    sources = [
        chemin
        for chemin in (RACINE / "console").rglob("*.py")
        if "tests" not in chemin.parts and "__pycache__" not in chemin.parts
    ]
    assert sources
    for chemin in sources:
        assert "sambo" not in chemin.read_text(encoding="utf-8").lower(), chemin


def _env_script(base: Path) -> dict:
    env = os.environ.copy()
    env.update(
        {
            "CONSOLE_BASE": str(base),
            "CONSOLE_MODE": "dev",
            "CONSOLE_SECRET": SECRET_TEST,
            "CONSOLE_COUT_BCRYPT": "4",
            "PYTHONPATH": str(RACINE),
        }
    )
    return env


def test_script_creer_licence_montre_la_cle_une_seule_fois(tmp_path):
    base = tmp_path / "console.db"
    base_donnees.initialiser_base(base)
    conn = base_donnees.connexion(base)
    try:
        officine_id = parc.creer_officine(
            conn, str(uuid.uuid4()), "Pharmacie Script"
        )
        conn.execute(
            "INSERT INTO operateurs (nom_utilisateur, mot_de_passe_hash) "
            "VALUES ('admin', '$2b$04$empreinte-factice')"
        )
        conn.commit()
    finally:
        conn.close()

    resultat = subprocess.run(
        [
            sys.executable,
            "-m",
            "console.scripts.creer_licence",
            "--officine-id",
            str(officine_id),
            "--operateur",
            "admin",
            "--formule",
            "essai",
            "--expire-le",
            "2027-11-12",
        ],
        cwd=str(RACINE),
        env=_env_script(base),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert resultat.returncode == 0, resultat.stderr
    cles = [
        mot
        for mot in resultat.stdout.replace("\n", " ").split()
        if mot.startswith("P360-")
    ]
    assert len(cles) == 1, resultat.stdout
    cle = cles[0]

    conn = base_donnees.connexion(base)
    try:
        licences = conn.execute("SELECT * FROM licences").fetchall()
        assert len(licences) == 1
        assert licences[0]["cle_empreinte"] == hashlib.sha256(
            cle.encode("utf-8")
        ).hexdigest()
        assert cle not in "\n".join(
            str(valeur) for ligne in licences for valeur in tuple(ligne)
        )
        journal = conn.execute("SELECT * FROM journal_console").fetchall()
        assert len(journal) == 1
        assert journal[0]["action"] == "emission_licence"
        assert cle not in "\n".join(
            str(valeur) for ligne in journal for valeur in tuple(ligne)
        )
    finally:
        conn.close()
