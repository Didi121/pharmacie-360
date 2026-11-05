"""Tests du chantier G (issue #17), volet journal.

- Aucune clé étrangère sur `journal.utilisateur_id` : supprimer un compte ne
  change JAMAIS la ligne d'audit (identifiant + nom figés).
- Le nom de l'auteur est recopié dans `utilisateur_nom` au moment de
  l'écriture, et la migration le recopie depuis les comptes existants.
- Le trigger append-only interdit tout UPDATE de `utilisateur_id`, y compris
  vers NULL (seul le SET NULL automatique d'une suppression de compte était
  toléré auparavant — il n'existe plus).
"""
import sqlite3

import pytest

from serveur.core import base_donnees, securite


def test_colonne_utilisateur_nom_existe(conn):
    """La table journal porte le nom figé de l'auteur."""
    colonnes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(journal)")}
    assert "utilisateur_nom" in colonnes


def test_journal_sans_cle_etrangere_sur_utilisateur_id(conn):
    """Plus de REFERENCES utilisateurs : une suppression de compte ne peut plus
    ni bloquer, ni modifier les lignes d'audit."""
    sql_table = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'journal'"
    ).fetchone()["sql"]
    assert "REFERENCES" not in sql_table


def test_update_utilisateur_id_vers_null_refuse(conn, pharmacien):
    """Un UPDATE qui met utilisateur_id à NULL est intercepté (avant, seul le
    SET NULL automatique d'une suppression de compte passait)."""
    securite.journaliser(conn, pharmacien, "test", "auteur")
    entree = conn.execute(
        "SELECT id FROM journal WHERE action = 'test'"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(
            "UPDATE journal SET utilisateur_id = NULL WHERE id = ?", (entree["id"],)
        )


def test_update_utilisateur_id_vers_un_autre_refuse(conn, pharmacien, vendeur):
    securite.journaliser(conn, pharmacien, "test", "auteur")
    entree = conn.execute(
        "SELECT id FROM journal WHERE action = 'test'"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(
            "UPDATE journal SET utilisateur_id = ? WHERE id = ?",
            (vendeur, entree["id"]),
        )


def test_update_utilisateur_nom_refuse(conn, pharmacien):
    securite.journaliser(conn, pharmacien, "test", "auteur")
    entree = conn.execute(
        "SELECT id FROM journal WHERE action = 'test'"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(
            "UPDATE journal SET utilisateur_nom = 'truqué' WHERE id = ?",
            (entree["id"],),
        )


def test_suppression_compte_conserve_identifiant_et_nom(conn, pharmacien):
    """Supprimer le compte de l'auteur ne touche pas la ligne d'audit : elle
    garde l'identifiant ET le nom figés au moment de l'écriture."""
    securite.journaliser(conn, pharmacien, "test", "avant suppression")
    avant = dict(conn.execute(
        "SELECT * FROM journal WHERE action = 'test'"
    ).fetchone())
    assert avant["utilisateur_id"] == pharmacien
    assert avant["utilisateur_nom"] == "dr.test"
    conn.execute("DELETE FROM utilisateurs WHERE id = ?", (pharmacien,))
    conn.commit()
    apres = dict(conn.execute(
        "SELECT * FROM journal WHERE action = 'test'"
    ).fetchone())
    assert apres == avant
    assert apres["utilisateur_nom"] == "dr.test"
    # La liste renvoie bien le nom figé, pas un tiret.
    assert securite.lister_journal(conn)[0]["auteur"] == "dr.test"


def test_ligne_systeme_sans_auteur(conn):
    """Une entrée du système (utilisateur_id=None) reste affichée « — »."""
    securite.journaliser(conn, None, "migration", "système")
    entree = securite.lister_journal(conn)[0]
    assert entree["utilisateur_id"] is None
    assert entree["utilisateur_nom"] == ""
    assert entree["auteur"] == "—"


def test_migration_reconstruit_le_journal_sans_fk(tmp_path):
    """Une base avec l'ancien journal (clé étrangère ON DELETE SET NULL) est
    reconstruite : le nom est recopié depuis les comptes et la suppression
    d'un compte laisse désormais la ligne intacte."""
    chemin = tmp_path / "ancien-journal-fk.db"
    connexion = base_donnees.connexion(chemin)
    connexion.executescript(
        """
        CREATE TABLE utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_utilisateur TEXT NOT NULL UNIQUE,
            mot_de_passe_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role)
        VALUES ('ancien.auteur', 'x', 'pharmacien');
        CREATE TABLE journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO journal (utilisateur_id, action, details)
        VALUES (1, 'vente', 'ancienne entrée');
        """
    )
    connexion.commit()
    connexion.close()
    base_donnees.initialiser_base(chemin)
    connexion = base_donnees.connexion(chemin)
    try:
        colonnes = {ligne["name"] for ligne in connexion.execute("PRAGMA table_info(journal)")}
        assert {"avant", "apres", "utilisateur_nom"} <= colonnes
        entree = connexion.execute(
            "SELECT * FROM journal WHERE action = 'vente'"
        ).fetchone()
        # Le nom a été recopié depuis le compte existant au moment de la migration.
        assert entree["utilisateur_nom"] == "ancien.auteur"
        # Plus de clé étrangère : la suppression du compte laisse la ligne telle quelle.
        connexion.execute("DELETE FROM utilisateurs WHERE id = 1")
        connexion.commit()
        apres = connexion.execute(
            "SELECT * FROM journal WHERE action = 'vente'"
        ).fetchone()
        assert apres["utilisateur_id"] == 1
        assert apres["utilisateur_nom"] == "ancien.auteur"
    finally:
        connexion.close()
