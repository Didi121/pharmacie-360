"""Tests de la connexion SQLite (issue #14, chantier D).

- timeout=5 : une base verrouillée (ex. sauvegarde en cours) fait attendre
  jusqu'à 5 s au lieu de faire échouer la requête immédiatement.
- le schéma est rejoué à chaque démarrage : les bases d'avant le chantier D
  reçoivent la table des avoirs sans intervention manuelle.
"""
import sqlite3

import pytest

from serveur.core import base_donnees


def test_connexion_attend_5_secondes_si_verrouillee(monkeypatch, tmp_path):
    """sqlite3.connect reçoit bien timeout=5."""
    captures: dict = {}
    vrai_connect = sqlite3.connect

    def faux_connect(chemin, **options):
        captures["options"] = options
        return vrai_connect(chemin)

    monkeypatch.setattr(base_donnees.sqlite3, "connect", faux_connect)
    connexion = base_donnees.connexion(tmp_path / "test.db")
    try:
        assert captures["options"].get("timeout") == 5
    finally:
        connexion.close()


def test_migration_cree_la_table_des_avoirs(tmp_path):
    """Une base créée avant le chantier D reçoit la table `avoirs` au démarrage."""
    chemin = tmp_path / "ancienne.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        # Simule une base d'avant le chantier D : pas de table des avoirs.
        conn.execute("DROP TABLE avoirs")
        conn.commit()
        tables = {ligne["name"] for ligne in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        assert "avoirs" not in tables
    finally:
        conn.close()
    # Le démarrage suivant rejoue le schéma : la table revient, sans perte.
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        tables = {ligne["name"] for ligne in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        assert "avoirs" in tables
    finally:
        conn.close()


def test_transaction_immediate_prend_le_verrou_des_l_ouverture(conn):
    """immediate=True démarre la transaction dès BEGIN IMMEDIATE, avant toute écriture.

    Avec une transaction DEFERRED (comportement par défaut de sqlite3), la
    transaction ne devient visible qu'à la première écriture : une seconde
    caisse pouvait lire un stock pendant qu'une vente le préparait. BEGIN
    IMMEDIATE prend le verrou d'écriture tout de suite.
    """
    assert not conn.in_transaction
    with base_donnees.transaction(conn, immediate=True):
        # Aucune écriture n'a encore eu lieu, mais la transaction est ouverte.
        assert conn.in_transaction
    assert not conn.in_transaction


def test_transaction_immediate_annule_tout_en_cas_d_erreur(conn):
    """Comme la transaction ordinaire : une erreur dans le bloc annule tout."""
    conn.execute("CREATE TABLE temporaire (valeur INTEGER)")
    with pytest.raises(RuntimeError, match="panne"):
        with base_donnees.transaction(conn, immediate=True):
            conn.execute("INSERT INTO temporaire (valeur) VALUES (1)")
            raise RuntimeError("panne")
    assert conn.execute("SELECT COUNT(*) AS n FROM temporaire").fetchone()["n"] == 0
