"""Tests des ventes (VEN-01 à VEN-10) — voir plan-tests.md."""
import pytest

from serveur.core import stock, ventes


# VEN-01 : une vente de plusieurs articles : total exact, stock décrémenté.
def test_vente_simple(conn, pharmacien, paracetamol):
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop toux", prix_vente_min=1000, stock=10,
        utilisateur_id=pharmacien,
    )
    vente = ventes.enregistrer_vente(
        conn,
        [{"medicament_id": paracetamol, "quantite": 3}, {"medicament_id": sirop, "quantite": 2}],
        pharmacien,
    )
    assert vente["total_min"] == 2900          # 3 × 300 + 2 × 1000
    assert len(vente["lignes"]) == 2
    assert vente["lignes"][0]["nom"] == "Paracétamol"
    assert vente["lignes"][0]["quantite"] == 3
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 47
    assert stock.obtenir_medicament(conn, sirop)["stock"] == 8


# VEN-02 : refus d'une vente sans articles.
def test_panier_vide(conn, pharmacien):
    with pytest.raises(ventes.ErreurVente, match="panier est vide"):
        ventes.enregistrer_vente(conn, [], pharmacien)


# VEN-03 : refus d'une quantité nulle ou négative.
def test_quantite_invalide(conn, pharmacien, paracetamol):
    with pytest.raises(ventes.ErreurVente, match="quantité"):
        ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 0}], pharmacien)
    with pytest.raises(ventes.ErreurVente, match="quantité"):
        ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": -2}], pharmacien)


# VEN-04 : stock manquant au milieu du panier → tout est annulé, rien n'est modifié.
def test_stock_insuffisant_annule_tout(conn, pharmacien, paracetamol):
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop", prix_vente_min=1000, stock=5,
        utilisateur_id=pharmacien,
    )
    with pytest.raises(ventes.ErreurVente, match="Stock insuffisant"):
        ventes.enregistrer_vente(
            conn,
            [
                {"medicament_id": paracetamol, "quantite": 2},   # disponible
                {"medicament_id": sirop, "quantite": 99},        # impossible
            ],
            pharmacien,
        )
    # La transaction a tout annulé : stocks intacts, aucune vente créée.
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50
    assert stock.obtenir_medicament(conn, sirop)["stock"] == 5
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0


# VEN-05 : les doublons d'un même article sont additionnés avant la vérification.
def test_lignes_dupliquees_agregees(conn, pharmacien, paracetamol):
    with pytest.raises(ventes.ErreurVente, match="Stock insuffisant"):
        ventes.enregistrer_vente(
            conn,
            [
                {"medicament_id": paracetamol, "quantite": 30},
                {"medicament_id": paracetamol, "quantite": 30},  # 60 au total > 50
            ],
            pharmacien,
        )
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0


# VEN-06 : vendre un article inexistant est refusé.
def test_medicament_inconnu(conn, pharmacien):
    with pytest.raises(ventes.ErreurVente, match="Aucun médicament"):
        ventes.enregistrer_vente(conn, [{"medicament_id": 9999, "quantite": 1}], pharmacien)


# VEN-07 : l'historique liste les ventes, la plus récente d'abord, avec le vendeur.
def test_historique(conn, pharmacien, vendeur, paracetamol):
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], vendeur)
    historique = ventes.lister_ventes(conn)
    assert len(historique) == 2
    assert historique[0]["vendeur"] == "vendeur.test"   # la plus récente
    assert historique[1]["vendeur"] == "dr.test"


# VEN-08 : le détail d'une vente contient ses lignes complètes.
def test_obtention_vente_avec_lignes(conn, pharmacien, paracetamol):
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 4}], pharmacien
    )
    detail = ventes.obtenir_vente(conn, vente["id"])
    assert detail["total_min"] == 1200
    assert detail["lignes"][0]["nom"] == "Paracétamol"
    assert detail["lignes"][0]["code"] == "CIP-TEST-001"
    assert detail["lignes"][0]["prix_unitaire_min"] == 300


# VEN-09 : les statistiques sont exactes, avant et après une vente.
def test_statistiques(conn, pharmacien, paracetamol):
    stats = ventes.statistiques(conn)
    assert stats["nb_medicaments"] == 1
    assert stats["nb_alertes"] == 0
    assert stats["total_ventes_jour_min"] == 0
    assert stats["marge_jour_min"] == 0
    assert stats["tva_jour_min"] == 0
    assert stats["nb_ventes_jour"] == 0
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien)
    stats = ventes.statistiques(conn)
    assert stats["nb_ventes_jour"] == 1
    assert stats["total_ventes_jour_min"] == 600
    assert stats["marge_jour_min"] == 300          # 2 × (300 - 150)


# VEN-10 : chaque vente est tracée dans le journal d'audit.
def test_vente_journalisee(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    entree = conn.execute("SELECT * FROM journal WHERE action = 'vente'").fetchone()
    assert entree is not None
    assert "Vente n°1" in entree["details"]
