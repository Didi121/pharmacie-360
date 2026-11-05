"""Tests du chantier B, PR 3/3 : journal avant/après + rapport de caisse par avoirs.

- Les colonnes avant/apres du journal existent et sont protégées par le
  trigger append-only (même en SQL direct) ; la migration les ajoute.
- La vente, l'entrée en stock, la réception et la validation d'inventaire
  écrivent le stock AVANT et APRÈS, avec le numéro de lot concerné.
- L'inventaire est en deux temps : comptage en brouillon (aucun effet),
  validation explicite qui applique et journalise ligne par ligne ; une ligne
  contrôlée sans la permission « gerer_produits_controles » est refusée.
- Le rapport de caisse lit les avoirs, plus le texte exact de l'annulation
  (conservé dans le journal, sans être relu par le rapport).
"""
import sqlite3

import pytest

from serveur.core import base_donnees, commandes, securite, stock, ventes


# --- Colonnes avant/apres et protection append-only --------------------------

def test_colonnes_avant_apres_existent(conn):
    colonnes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(journal)")}
    assert {"avant", "apres"} <= colonnes


def test_migration_ajoute_les_colonnes_avant_apres(tmp_path):
    """Une base avec l'ancien journal (sans avant/apres) reçoit les colonnes."""
    chemin = tmp_path / "ancien-journal.db"
    connexion = base_donnees.connexion(chemin)
    connexion.executescript(
        """
        CREATE TABLE journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER,
            action TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    connexion.commit()
    connexion.close()
    base_donnees.initialiser_base(chemin)
    connexion = base_donnees.connexion(chemin)
    try:
        colonnes = {ligne["name"] for ligne in connexion.execute("PRAGMA table_info(journal)")}
        assert {"avant", "apres"} <= colonnes
    finally:
        connexion.close()


def test_journal_append_only_protege_avant_apres(conn, pharmacien):
    """Les valeurs avant/apres ne peuvent être ni modifiées ni effacées, même en SQL."""
    securite.journaliser(conn, pharmacien, "test", "avant/apres", avant=10, apres=7)
    entree = conn.execute(
        "SELECT id FROM journal WHERE action = 'test'"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE journal SET avant = 999 WHERE id = ?", (entree["id"],))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE journal SET apres = NULL WHERE id = ?", (entree["id"],))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM journal WHERE id = ?", (entree["id"],))


def test_lister_journal_expose_avant_apres(conn, pharmacien):
    securite.journaliser(conn, pharmacien, "test", "exposé", avant=3, apres=5)
    entree = securite.lister_journal(conn)[0]
    assert entree["avant"] == 3
    assert entree["apres"] == 5


# --- Vente, entrée, réception : stock avant et après -------------------------

def test_vente_journalise_avant_apres_et_lot(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien
    )
    entree = conn.execute("SELECT * FROM journal WHERE action = 'vente'").fetchone()
    assert entree["avant"] == 50
    assert entree["apres"] == 48
    assert "50 → 48" in entree["details"]
    assert "OUVERTURE" in entree["details"]   # le lot sorti (FEFO)


def test_vente_multi_lignes_journalise_chaque_ligne(conn, pharmacien, paracetamol):
    sirop = stock.ajouter_medicament(
        conn, code="S-MULTI", nom="Sirop", stock=10, prix_vente_min=1000,
        utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(
        conn,
        [
            {"medicament_id": paracetamol, "quantite": 1},
            {"medicament_id": sirop, "quantite": 3},
        ],
        pharmacien,
    )
    entrees = conn.execute(
        "SELECT * FROM journal WHERE action = 'vente' ORDER BY id"
    ).fetchall()
    assert [(e["avant"], e["apres"]) for e in entrees] == [(50, 49), (10, 7)]
    assert all("Vente n°1" in e["details"] for e in entrees)


def test_entree_stock_journalise_avant_apres(conn, pharmacien, paracetamol):
    stock.reapprovisionner(
        conn, paracetamol, 20, numero_lot="LOT-R1", date_peremption="2028-01-01",
        utilisateur_id=pharmacien,
    )
    entree = conn.execute(
        "SELECT * FROM journal WHERE action = 'reapprovisionnement'"
    ).fetchone()
    assert entree["avant"] == 50
    assert entree["apres"] == 70
    assert "50 → 70" in entree["details"]


def test_reception_journalise_avant_apres(conn, pharmacien, paracetamol):
    conn.execute("UPDATE medicaments SET fournisseur_id = NULL WHERE id = ?", (paracetamol,))
    conn.commit()
    fournisseur = conn.execute(
        "INSERT INTO fournisseurs (nom) VALUES ('Labo') RETURNING id"
    ).fetchone()["id"]
    conn.execute(
        "UPDATE medicaments SET fournisseur_id = ? WHERE id = ?", (fournisseur, paracetamol)
    )
    conn.commit()
    commande = commandes.creer_commande(
        conn, fournisseur,
        [{"medicament_id": paracetamol, "quantite": 15}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande["id"], "envoyee", utilisateur_id=pharmacien)
    commandes.receptionner_commande(
        conn, commande["id"],
        [{"medicament_id": paracetamol, "quantite": 15,
          "numero_lot": "LOT-REC", "date_peremption": "2028-05-01"}],
        utilisateur_id=pharmacien,
    )
    entree = conn.execute(
        "SELECT * FROM journal WHERE action = 'reception_commande'"
    ).fetchone()
    assert entree["avant"] == 50
    assert entree["apres"] == 65
    assert "50 → 65" in entree["details"]
    assert "LOT-REC" in entree["details"]


# --- Inventaire en deux temps ------------------------------------------------

def test_inventaire_brouillon_n_applique_rien(conn, pharmacien, paracetamol):
    brouillon = stock.enregistrer_inventaire(
        conn, [{"medicament_id": paracetamol, "stock_reel": 42}],
        utilisateur_id=pharmacien,
    )
    assert brouillon["statut"] == "brouillon"
    assert brouillon["lignes"][0]["ecart"] == -8
    # Rien n'a bougé : stock intact, aucune trace d'audit.
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM journal WHERE action = 'inventaire'"
    ).fetchone()["n"] == 0


def test_inventaire_validation_applique_et_trace(conn, pharmacien, paracetamol):
    brouillon = stock.enregistrer_inventaire(
        conn, [{"medicament_id": paracetamol, "stock_reel": 42}],
        utilisateur_id=pharmacien,
    )
    resultat = stock.valider_inventaire(
        conn, brouillon["id"], utilisateur_id=pharmacien,
    )
    assert resultat["statut"] == "valide"
    assert resultat["lignes"][0] == {
        "medicament_id": paracetamol, "nom": "Paracétamol",
        "avant": 50, "apres": 42, "ecart": -8,
    }
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 42
    entree = conn.execute(
        "SELECT * FROM journal WHERE action = 'inventaire'"
    ).fetchone()
    assert entree["avant"] == 50
    assert entree["apres"] == 42
    assert entree["utilisateur_id"] == pharmacien     # l'opérateur
    assert "OUVERTURE" in entree["details"]           # le n° de lot concerné
    assert "Africa/Porto-Novo" in entree["details"]   # la date de l'horloge locale


def test_inventaire_deja_valide_refuse(conn, pharmacien, paracetamol):
    brouillon = stock.enregistrer_inventaire(
        conn, [{"medicament_id": paracetamol, "stock_reel": 42}],
        utilisateur_id=pharmacien,
    )
    stock.valider_inventaire(conn, brouillon["id"], utilisateur_id=pharmacien)
    with pytest.raises(stock.ErreurStock, match="déjà validé"):
        stock.valider_inventaire(conn, brouillon["id"], utilisateur_id=pharmacien)


def test_inventaire_inconnu_refuse(conn, pharmacien):
    with pytest.raises(stock.ErreurStock, match="Aucun inventaire"):
        stock.valider_inventaire(conn, 9999, utilisateur_id=pharmacien)


def test_inventaire_controle_sans_permission_refuse(conn, pharmacien, paracetamol):
    conn.execute("UPDATE medicaments SET liste = 'stupéfiants' WHERE id = ?", (paracetamol,))
    conn.commit()
    # Sans la permission « gerer_produits_controles » : la saisie est refusée…
    with pytest.raises(stock.ErreurStock, match="stupéfiant"):
        stock.enregistrer_inventaire(
            conn, [{"medicament_id": paracetamol, "stock_reel": 40}],
            utilisateur_id=pharmacien, autorise_controles=False,
        )
    # …et la validation aussi (le brouillon est posé à la main ici).
    curseur = conn.execute("INSERT INTO inventaires (utilisateur_id) VALUES (?)", (pharmacien,))
    inventaire_id = curseur.lastrowid
    conn.execute(
        "INSERT INTO lignes_inventaire (inventaire_id, medicament_id, stock_reel)"
        " VALUES (?, ?, ?)",
        (inventaire_id, paracetamol, 40),
    )
    conn.commit()
    with pytest.raises(stock.ErreurStock, match="stupéfiant"):
        stock.valider_inventaire(
            conn, inventaire_id, utilisateur_id=pharmacien, autorise_controles=False,
        )
    # Rien n'a été appliqué.
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50


def test_inventaire_controle_avec_permission_passe(conn, pharmacien, paracetamol):
    conn.execute("UPDATE medicaments SET liste = 'stupéfiants' WHERE id = ?", (paracetamol,))
    conn.commit()
    brouillon = stock.enregistrer_inventaire(
        conn, [{"medicament_id": paracetamol, "stock_reel": 40}],
        utilisateur_id=pharmacien, autorise_controles=True,
    )
    resultat = stock.valider_inventaire(
        conn, brouillon["id"], utilisateur_id=pharmacien, autorise_controles=True,
    )
    assert resultat["statut"] == "valide"
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 40


# --- Rapport de caisse : les avoirs, plus le texte exact de l'annulation ------

def test_annulation_conserve_le_texte_exact(conn, pharmacien, paracetamol):
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien
    )
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    entrees = conn.execute(
        "SELECT details FROM journal WHERE action = 'annulation_vente'"
    ).fetchall()
    assert [e["details"] for e in entrees] == [
        f"Annulation de la vente n°{vente['id']} (stock restauré)"
    ]


def test_rapport_caisse_lit_les_avoirs_pas_le_texte(conn, pharmacien, paracetamol):
    """Un texte d'annulation planté sans avoir ne fausse plus le rapport."""
    # Un faux texte exact « Annulation de la vente n°1… » dans le journal,
    # SANS avoir correspondant : le rapport doit l'ignorer.
    securite.journaliser(
        conn, pharmacien, "annulation_vente",
        "Annulation de la vente n°1 (stock restauré)",
    )
    rapport = ventes.rapport_caisse(conn)
    assert rapport["nb_annulations_jour"] == 0
    assert rapport["rembourse_jour_min"] == 0
    # Une vraie annulation crée un avoir : le rapport la compte par l'avoir.
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien
    )
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    rapport = ventes.rapport_caisse(conn)
    assert rapport["nb_annulations_jour"] == 1
    assert rapport["rembourse_jour_min"] == 600
