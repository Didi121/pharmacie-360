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


# --- Chantier B, PR 3/3 : blocage ≤ 30 jours et péremptions à 180 jours -------

def test_vente_refuse_un_lot_a_moins_de_30_jours(conn, pharmacien, monkeypatch):
    """Un lot à 30 jours ou moins de sa péremption ne peut plus être servi.

    Le jour de référence est l'horloge Africa/Porto-Novo (jour local) :
    le FEFO place ce lot en tête, la vente est refusée, rien n'est écrit.
    """
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-11-05")
    identifiant = stock.ajouter_medicament(
        conn, code="L-PROCHE", nom="Proche", stock=0, prix_vente_min=200,
        utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, identifiant, 2, numero_lot="L-PROCHE", date_peremption="2026-11-30",
        utilisateur_id=pharmacien,
    )                                                    # 25 jours → refusé
    stock.reapprovisionner(
        conn, identifiant, 5, numero_lot="L-LOIN", date_peremption="2027-06-01",
        utilisateur_id=pharmacien,
    )                                                    # servable
    with pytest.raises(ventes.ErreurVente, match="vente refusée"):
        ventes.enregistrer_vente(
            conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
        )
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-PROCHE": 2, "L-LOIN": 5}
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0


def test_vente_accepte_un_lot_au_dela_de_30_jours(conn, pharmacien, monkeypatch):
    """À 31 jours et plus de la péremption, le lot reste servable."""
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-11-05")
    identifiant = stock.ajouter_medicament(
        conn, code="L-OK", nom="OK", stock=0, prix_vente_min=200,
        utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, identifiant, 2, numero_lot="L-OK", date_peremption="2026-12-07",
        utilisateur_id=pharmacien,
    )                                                    # 32 jours → servable
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
    )
    assert vente["total_min"] == 200
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 1


def test_peremptions_affichage_180_jours(conn, pharmacien):
    """Le tableau de bord suit les péremptions à 6 mois (180 jours).

    Un lot à 5 mois (150 jours) apparaît ; un lot à 7 mois (210 jours) non.
    """
    from datetime import date, timedelta

    aujourd_hui = date.today()
    dans_150_jours = (aujourd_hui + timedelta(days=150)).isoformat()
    dans_210_jours = (aujourd_hui + timedelta(days=210)).isoformat()
    proche = stock.ajouter_medicament(
        conn, code="CIP-150", nom="Cinq mois", stock=0, utilisateur_id=pharmacien,
    )
    lointain = stock.ajouter_medicament(
        conn, code="CIP-210", nom="Sept mois", stock=0, utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, proche, 3, numero_lot="L-150", date_peremption=dans_150_jours,
        utilisateur_id=pharmacien,
    )
    stock.reapprovisionner(
        conn, lointain, 3, numero_lot="L-210", date_peremption=dans_210_jours,
        utilisateur_id=pharmacien,
    )
    peremptions = stock.lister_peremptions(conn)
    codes = {p["code"] for p in peremptions}
    assert "CIP-150" in codes
    assert "CIP-210" not in codes
    # La ligne nomme le lot concerné (traçabilité).
    pertinente = next(p for p in peremptions if p["code"] == "CIP-150")
    assert pertinente["numero_lot"] == "L-150"
    assert pertinente["quantite"] == 3
