"""Tests de la table `lots` et du FEFO (issue #12, chantier B, PR 2).

- Le stock affiché est la SOMME des quantités des lots.
- La vente sort le lot qui périme en premier (FEFO) et refuse un lot périmé.
- Les réceptions exigent un numéro de lot et une péremption ; « recue » ne
  passe plus par changer_statut et envoye_le n'est pas réécrit.
- La migration donne un lot d'ouverture aux produits à stock réel.
"""
import pytest
from datetime import date, timedelta

from serveur.core import base_donnees, commandes, horloge, stock, ventes


def _lot(conn, medicament_id, numero_lot, date_peremption, quantite, prix_achat_min=0):
    """Insère directement un lot (contrôle précis des dates pour les tests FEFO)."""
    conn.execute(
        "INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)"
        " VALUES (?, ?, ?, ?, ?)",
        (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min),
    )
    conn.commit()


def _produit_vide(conn, pharmacien, code="CIP-L", nom="Lot-test"):
    """Un article sans stock initial (les lots sont posés à la main ensuite)."""
    return stock.ajouter_medicament(
        conn, code=code, nom=nom, prix_achat_min=100, prix_vente_min=200,
        stock=0, utilisateur_id=pharmacien,
    )


# --- Le stock affiché est la somme des lots ---------------------------------

def test_ajout_avec_stock_cree_un_lot_d_ouverture(conn, pharmacien):
    """Un nouvel article avec stock initial reçoit un lot d'ouverture."""
    identifiant = stock.ajouter_medicament(
        conn, code="CIP-O", nom="Ouverture", prix_achat_min=150, prix_vente_min=300,
        stock=50, utilisateur_id=pharmacien,
    )
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["numero_lot"] == "OUVERTURE"
    assert lots[0]["quantite"] == 50
    assert lots[0]["prix_achat_min"] == 150
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 50


def test_ajout_sans_stock_n_a_pas_de_lot(conn, pharmacien):
    identifiant = _produit_vide(conn, pharmacien)
    assert stock.lister_lots(conn, identifiant) == []
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 0


def test_migration_cree_un_lot_d_ouverture_sans_remise_a_zero(tmp_path):
    """Une base d'avant la table des lots reçoit un lot d'ouverture par article à stock réel."""
    chemin = tmp_path / "ancienne.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        # Simule une base d'avant le chantier B : pas de table des lots,
        # des articles avec un stock réel (7, 12) et un article vide (0).
        conn.execute("DROP TABLE lots")
        conn.commit()
        conn.execute(
            "INSERT INTO medicaments (code, nom, prix_achat_min, prix_vente_min, stock,"
            " numero_lot, date_peremption) VALUES ('C1', 'Réel loté', 150, 300, 7,"
            " 'LOT-9', '2028-01-01')"
        )
        conn.execute(
            "INSERT INTO medicaments (code, nom, prix_achat_min, prix_vente_min, stock)"
            " VALUES ('C2', 'Réel sans lot', 200, 400, 12)"
        )
        conn.execute(
            "INSERT INTO medicaments (code, nom, prix_achat_min, prix_vente_min, stock)"
            " VALUES ('C3', 'Vide', 100, 200, 0)"
        )
        conn.commit()
    finally:
        conn.close()
    # Le démarrage suivant rejoue le schéma et migre les stocks vers les lots.
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        lots = [dict(ligne) for ligne in conn.execute("SELECT * FROM lots ORDER BY id")]
        assert len(lots) == 2
        par_code = {
            dict(conn.execute("SELECT id, code FROM medicaments WHERE id = ?", (lot["medicament_id"],)).fetchone())["code"]: lot
            for lot in lots
        }
        # Le lot d'ouverture reprend le numéro enregistré sur la fiche…
        assert par_code["C1"]["numero_lot"] == "LOT-9"
        assert par_code["C1"]["date_peremption"] == "2028-01-01"
        assert par_code["C1"]["quantite"] == 7
        # …sinon « OUVERTURE ». Jamais de remise à zéro.
        assert par_code["C2"]["numero_lot"] == "OUVERTURE"
        assert par_code["C2"]["quantite"] == 12
        assert par_code["C2"]["prix_achat_min"] == 200
        # L'article vide n'a pas de lot, et rien n'a été remis à zéro.
        assert stock.obtenir_medicament(conn, 1)["stock"] == 7
        assert stock.obtenir_medicament(conn, 2)["stock"] == 12
        assert stock.obtenir_medicament(conn, 3)["stock"] == 0
    finally:
        conn.close()


# --- FEFO à la vente --------------------------------------------------------

def test_vente_sort_le_lot_qui_perime_en_premier(conn, pharmacien):
    """FEFO : le lot dont la péremption est la plus proche sort d'abord."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-TARD", "2028-01-01", 10)
    _lot(conn, identifiant, "L-TOT", "2027-01-01", 4)
    ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 3}], pharmacien)
    lots = {lot["numero_lot"]: lot for lot in stock.lister_lots(conn, identifiant)}
    assert lots["L-TOT"]["quantite"] == 1      # 4 - 3 : le plus proche est sorti
    assert lots["L-TARD"]["quantite"] == 10    # intact
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 11


def test_vente_repartie_sur_plusieurs_lots(conn, pharmacien):
    """Une vente plus grande que le premier lot entame les lots suivants."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-1", "2027-01-01", 4)
    _lot(conn, identifiant, "L-2", "2028-01-01", 10)
    ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 6}], pharmacien)
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-2": 8}                   # L-1 vidé et supprimé, L-2 entamé
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 8


def test_vente_refuse_un_lot_perime(conn, pharmacien):
    """FEFO met le lot périmé en tête : la vente est refusée, rien n'est écrit."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-PERIME", "2020-01-01", 1)
    _lot(conn, identifiant, "L-VALIDE", "2027-01-01", 10)
    with pytest.raises(ventes.ErreurVente, match="périmé"):
        ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien)
    # Rien n'a bougé (le lot périmé est toujours là, à écarter par inventaire).
    lots = {lot["numero_lot"]: lot for lot in stock.lister_lots(conn, identifiant)}
    assert lots["L-PERIME"]["quantite"] == 1
    assert lots["L-VALIDE"]["quantite"] == 10
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0


def test_lot_sans_peremption_n_est_jamais_refuse(conn, pharmacien):
    """Un lot sans date de péremption connue sort en dernier, sans blocage."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-SANS", "", 3)
    _lot(conn, identifiant, "L-DATE", "2027-01-01", 5)
    ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 2}], pharmacien)
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-SANS": 3, "L-DATE": 3}


def test_vente_refuse_un_lot_a_moins_de_30_jours(conn, pharmacien, monkeypatch):
    """Un lot à 30 jours ou moins de sa péremption ne peut plus être servi.

    Le jour de référence est l'horloge Africa/Porto-Novo (jour local) :
    le FEFO place ce lot en tête, la vente est refusée, rien n'est écrit.
    """
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-11-05")
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-PROCHE", "2026-11-30", 2)   # 25 jours → refusé
    _lot(conn, identifiant, "L-LOIN", "2027-06-01", 5)     # servable
    with pytest.raises(ventes.ErreurVente, match="vente refusée"):
        ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien)
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-PROCHE": 2, "L-LOIN": 5}
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0


def test_vente_accepte_un_lot_au_dela_de_30_jours(conn, pharmacien, monkeypatch):
    """À 31 jours et plus de la péremption, le lot reste servable."""
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-11-05")
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-OK", "2026-12-07", 2)   # 32 jours → servable
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
    )
    assert vente["total_min"] == 200
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 1


def test_peremptions_affichage_180_jours(conn, pharmacien):
    """Le tableau de bord suit les péremptions à 6 mois (180 jours).

    Un lot à 5 mois (150 jours) apparaît ; un lot à 7 mois (210 jours) non.
    """
    aujourd_hui = date.today()
    dans_150_jours = (aujourd_hui + timedelta(days=150)).isoformat()
    dans_210_jours = (aujourd_hui + timedelta(days=210)).isoformat()
    proche = _produit_vide(conn, pharmacien, code="CIP-150", nom="Cinq mois")
    lointain = _produit_vide(conn, pharmacien, code="CIP-210", nom="Sept mois")
    _lot(conn, proche, "L-150", dans_150_jours, 3)
    _lot(conn, lointain, "L-210", dans_210_jours, 3)
    peremptions = stock.lister_peremptions(conn)
    codes = {p["code"] for p in peremptions}
    assert "CIP-150" in codes
    assert "CIP-210" not in codes
    # La ligne nomme le lot concerné (traçabilité).
    pertinente = next(p for p in peremptions if p["code"] == "CIP-150")
    assert pertinente["numero_lot"] == "L-150"
    assert pertinente["quantite"] == 3


# --- Réceptions et commandes ------------------------------------------------

def test_reception_exige_lot_et_peremption(conn, pharmacien):
    """Chaque ligne reçue doit porter un numéro de lot ET une péremption."""
    fournisseur = conn.execute("INSERT INTO fournisseurs (nom) VALUES ('Labo') RETURNING id").fetchone()["id"]
    identifiant = _produit_vide(conn, pharmacien)
    conn.execute("UPDATE medicaments SET fournisseur_id = ? WHERE id = ?", (fournisseur, identifiant))
    conn.commit()
    commande = commandes.creer_commande(
        conn, fournisseur, [{"medicament_id": identifiant, "quantite": 5}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande["id"], "envoyee", utilisateur_id=pharmacien)
    with pytest.raises(commandes.ErreurCommande, match="lot"):
        commandes.receptionner_commande(
            conn, commande["id"],
            [{"medicament_id": identifiant, "quantite": 5, "date_peremption": "2028-01-01"}],
            utilisateur_id=pharmacien,
        )
    with pytest.raises(commandes.ErreurCommande, match="péremption"):
        commandes.receptionner_commande(
            conn, commande["id"],
            [{"medicament_id": identifiant, "quantite": 5, "numero_lot": "LOT-A"}],
            utilisateur_id=pharmacien,
        )
    # La commande n'est toujours pas reçue et le stock n'a pas bougé.
    assert commandes.obtenir_commande(conn, commande["id"])["statut"] == "envoyee"
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 0


def test_reception_cree_un_lot_sans_ecraser_le_precedent(conn, pharmacien):
    """Deux réceptions de lots différents cohabitent : plus d'écrasement."""
    fournisseur = conn.execute("INSERT INTO fournisseurs (nom) VALUES ('Labo') RETURNING id").fetchone()["id"]
    identifiant = _produit_vide(conn, pharmacien)
    conn.execute("UPDATE medicaments SET fournisseur_id = ? WHERE id = ?", (fournisseur, identifiant))
    conn.commit()
    commande = commandes.creer_commande(
        conn, fournisseur, [{"medicament_id": identifiant, "quantite": 5}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande["id"], "envoyee", utilisateur_id=pharmacien)
    commandes.receptionner_commande(
        conn, commande["id"],
        [{"medicament_id": identifiant, "quantite": 5,
          "numero_lot": "LOT-1", "date_peremption": "2027-06-30"}],
        utilisateur_id=pharmacien,
    )
    commande2 = commandes.creer_commande(
        conn, fournisseur, [{"medicament_id": identifiant, "quantite": 8}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande2["id"], "envoyee", utilisateur_id=pharmacien)
    commandes.receptionner_commande(
        conn, commande2["id"],
        [{"medicament_id": identifiant, "quantite": 8,
          "numero_lot": "LOT-2", "date_peremption": "2028-01-01"}],
        utilisateur_id=pharmacien,
    )
    lots = {lot["numero_lot"]: lot for lot in stock.lister_lots(conn, identifiant)}
    assert lots["LOT-1"]["quantite"] == 5
    assert lots["LOT-2"]["quantite"] == 8
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 13


def test_reception_meme_lot_s_additionne(conn, pharmacien):
    """Recevoir deux fois le même numéro de lot complète la même ligne de lot."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "LOT-X", "2028-01-01", 5)
    stock.reapprovisionner(
        conn, identifiant, 4, numero_lot="LOT-X", date_peremption="2028-01-01",
        utilisateur_id=pharmacien,
    )
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["quantite"] == 9


def test_changer_statut_recue_est_refuse(conn, pharmacien):
    """« recue » ne passe plus par changer_statut : le stock reste intact."""
    fournisseur = conn.execute("INSERT INTO fournisseurs (nom) VALUES ('Labo') RETURNING id").fetchone()["id"]
    identifiant = _produit_vide(conn, pharmacien)
    conn.execute("UPDATE medicaments SET fournisseur_id = ? WHERE id = ?", (fournisseur, identifiant))
    conn.commit()
    commande = commandes.creer_commande(
        conn, fournisseur, [{"medicament_id": identifiant, "quantite": 5}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande["id"], "envoyee", utilisateur_id=pharmacien)
    envoye_avant = commandes.obtenir_commande(conn, commande["id"])["envoye_le"]
    with pytest.raises(commandes.ErreurCommande, match="réceptionner"):
        commandes.changer_statut(conn, commande["id"], "recue", utilisateur_id=pharmacien)
    assert commandes.obtenir_commande(conn, commande["id"])["statut"] == "envoyee"
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 0
    assert commandes.obtenir_commande(conn, commande["id"])["envoye_le"] == envoye_avant


def test_envoye_le_n_est_pas_reecrit_a_la_reception(conn, pharmacien):
    """L'heure d'envoi reste celle du passage à « envoyee », même après réception."""
    fournisseur = conn.execute("INSERT INTO fournisseurs (nom) VALUES ('Labo') RETURNING id").fetchone()["id"]
    identifiant = _produit_vide(conn, pharmacien)
    conn.execute("UPDATE medicaments SET fournisseur_id = ? WHERE id = ?", (fournisseur, identifiant))
    conn.commit()
    commande = commandes.creer_commande(
        conn, fournisseur, [{"medicament_id": identifiant, "quantite": 5}],
        utilisateur_id=pharmacien,
    )
    commandes.changer_statut(conn, commande["id"], "envoyee", utilisateur_id=pharmacien)
    envoye_le = commandes.obtenir_commande(conn, commande["id"])["envoye_le"]
    assert envoye_le  # l'envoi a une heure
    commandes.receptionner_commande(
        conn, commande["id"],
        [{"medicament_id": identifiant, "quantite": 5,
          "numero_lot": "LOT-R", "date_peremption": "2028-01-01"}],
        utilisateur_id=pharmacien,
    )
    detail = commandes.obtenir_commande(conn, commande["id"])
    assert detail["statut"] == "recue"
    assert detail["envoye_le"] == envoye_le


# --- Annulation et inventaire ------------------------------------------------

def test_annulation_restaure_le_lot_le_plus_proche(conn, pharmacien):
    """Une vente annulée remet les unités dans le lot qui périme en premier."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-1", "2027-01-01", 2)
    _lot(conn, identifiant, "L-2", "2028-01-01", 5)
    vente = ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien)
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-1": 2, "L-2": 5}
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 7


def test_annulation_sans_lot_restant_cree_un_lot_de_retour(conn, pharmacien):
    """Si la vente a vidé le dernier lot, un lot de retour est créé."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-1", "2027-01-01", 1)
    vente = ventes.enregistrer_vente(conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien)
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 0
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["numero_lot"] == f"RETOUR-{vente['id']}"
    assert lots[0]["quantite"] == 1


def test_inventaire_ajuste_les_lots(conn, pharmacien):
    """L'inventaire porte l'écart sur les lots, dans l'ordre FEFO."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-1", "2027-01-01", 3)
    _lot(conn, identifiant, "L-2", "2028-01-01", 5)
    resultats = stock.enregistrer_inventaire(
        conn, [{"medicament_id": identifiant, "stock_reel": 10}], utilisateur_id=pharmacien
    )
    assert resultats[0]["avant"] == 8
    assert resultats[0]["apres"] == 10
    assert resultats[0]["ecart"] == 2
    # L'écart positif est porté sur le lot qui périme en premier.
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-1": 5, "L-2": 5}
    # Un écart négatif retire d'abord des lots qui périment en premier.
    stock.enregistrer_inventaire(
        conn, [{"medicament_id": identifiant, "stock_reel": 2}], utilisateur_id=pharmacien
    )
    lots = {lot["numero_lot"]: lot["quantite"] for lot in stock.lister_lots(conn, identifiant)}
    assert lots == {"L-2": 2}
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 2


def test_inventaire_cree_un_lot_si_aucun_n_existe(conn, pharmacien):
    """Compter un article sans lot (écart positif) crée un lot."""
    identifiant = _produit_vide(conn, pharmacien)
    stock.enregistrer_inventaire(
        conn, [{"medicament_id": identifiant, "stock_reel": 4}], utilisateur_id=pharmacien
    )
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["quantite"] == 4
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 4


# --- Péremptions, valeur du stock, suppressions -------------------------------

def test_peremptions_listent_les_lots(conn, pharmacien):
    """Les alertes de péremption portent sur les LOTS (quantité réelle)."""
    identifiant = _produit_vide(conn, pharmacien, code="CIP-P", nom="Périme")
    _lot(conn, identifiant, "L-PERIME", "2020-01-01", 2)
    _lot(conn, identifiant, "L-VALIDE", "2030-01-01", 5)
    peremptions = stock.lister_peremptions(conn)
    pertinentes = [p for p in peremptions if p["id"] == identifiant]
    assert len(pertinentes) == 1
    assert pertinentes[0]["numero_lot"] == "L-PERIME"
    assert pertinentes[0]["quantite"] == 2
    assert pertinentes[0]["stock"] == 7   # le stock total de l'article


def test_lots_vides_ignores_des_peremptions(conn, pharmacien):
    """Un lot périmé déjà vidé (par inventaire) ne remonte plus dans les alertes."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-PERIME", "2020-01-01", 2)
    stock.enregistrer_inventaire(
        conn, [{"medicament_id": identifiant, "stock_reel": 0}], utilisateur_id=pharmacien
    )
    assert [p for p in stock.lister_peremptions(conn) if p["id"] == identifiant] == []


def test_lister_lots_trie_par_peremption(conn, pharmacien):
    """Les lots sont listés du plus proche de la péremption au plus lointain."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-SANS", "", 1)
    _lot(conn, identifiant, "L-2028", "2028-01-01", 1)
    _lot(conn, identifiant, "L-2027", "2027-01-01", 1)
    numeros = [lot["numero_lot"] for lot in stock.lister_lots(conn, identifiant)]
    assert numeros == ["L-2027", "L-2028", "L-SANS"]


def test_suppression_medicament_supprime_ses_lots(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="CIP-S", nom="Supprimé", prix_achat_min=100, prix_vente_min=200,
        stock=5, utilisateur_id=pharmacien,
    )
    stock.supprimer_medicament(conn, identifiant, utilisateur_id=pharmacien)
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM lots WHERE medicament_id = ?", (identifiant,)
    ).fetchone()["n"] == 0


def test_modifier_stock_ajuste_les_lots(conn, pharmacien):
    """En attendant la PR 3, modifier le stock porte l'écart sur les lots."""
    identifiant = _produit_vide(conn, pharmacien)
    _lot(conn, identifiant, "L-1", "2027-01-01", 3)
    stock.modifier_medicament(conn, identifiant, stock=10, utilisateur_id=pharmacien)
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 10
    lots = stock.lister_lots(conn, identifiant)
    assert len(lots) == 1
    assert lots[0]["quantite"] == 10
