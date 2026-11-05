"""Lots, FEFO, lot d'ouverture — chantier B, PR 2/3 (issue #12)."""
import pytest

from serveur.core import base_donnees, horloge, stock, ventes


def test_ajout_cree_un_lot_d_ouverture(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="L1", nom="Sirop", stock=20, prix_achat_min=100,
        utilisateur_id=pharmacien,
    )
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["numero_lot"] == "OUVERTURE"
    assert lots[0]["quantite"] == 20
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 20


def test_migration_lot_d_ouverture_sans_remettre_a_zero(tmp_path):
    """Un stock réel déjà en base devient un lot d'ouverture, jamais 0."""
    chemin = tmp_path / "avant-lots.db"
    conn = base_donnees.connexion(chemin)
    conn.executescript(
        """
        CREATE TABLE medicaments (
            id INTEGER PRIMARY KEY, code TEXT, nom TEXT,
            prix_achat_min INTEGER, prix_vente_min INTEGER,
            stock INTEGER, seuil_alerte INTEGER DEFAULT 5,
            numero_lot TEXT DEFAULT '', date_peremption TEXT DEFAULT '',
            controle INTEGER DEFAULT 0, tva_taux INTEGER DEFAULT 0, dci TEXT DEFAULT '',
            dosage TEXT DEFAULT '', forme TEXT DEFAULT '',
            cree_le TEXT DEFAULT '', modifie_le TEXT DEFAULT ''
        );
        INSERT INTO medicaments (id, code, nom, prix_achat_min, prix_vente_min, stock)
        VALUES (1, 'A', 'A', 10, 20, 7);
        """
    )
    conn.commit()
    conn.close()
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    lots = conn.execute("SELECT numero_lot, quantite FROM lots").fetchall()
    assert len(lots) == 1
    assert lots[0]["numero_lot"] == "OUVERTURE"
    assert lots[0]["quantite"] == 7
    conn.close()


def test_deux_lots_vente_fefo(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="L2", nom="Amoxi", stock=0, prix_vente_min=300, utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, identifiant, 5, numero_lot="LOT-LOIN", date_peremption="2029-01-01",
        utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, identifiant, 3, numero_lot="LOT-PROCHE", date_peremption="2027-06-01",
        utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 4}], pharmacien
    )
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert "LOT-PROCHE" not in lots
    assert lots["LOT-LOIN"] == 4


def test_vente_lot_perime_refusee(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="L3", nom="Périmé", stock=0, prix_vente_min=100, utilisateur_id=pharmacien,
    )
    hier = "2020-01-01"
    assert hier < horloge.date_porto_novo()
    stock.reapprovisionner(
        conn, identifiant, 10, numero_lot="LOT-PERIME", date_peremption=hier,
        utilisateur_id=pharmacien,
    )
    with pytest.raises(ventes.ErreurVente, match="périmé"):
        ventes.enregistrer_vente(
            conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
        )
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 10


def test_modifier_ne_change_pas_le_stock(conn, pharmacien, paracetamol):
    with pytest.raises(stock.ErreurStock, match="inventaire"):
        stock.modifier_medicament(conn, paracetamol, stock=1, utilisateur_id=pharmacien)
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50


def test_annulation_restaure_un_lot(conn, pharmacien, paracetamol):
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 5}], pharmacien
    )
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 45
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50
