"""Tests du script d'ajout de stock en masse (démo)."""
from datetime import date, timedelta

import pytest

from scripts import ajouter_stock
from serveur.core import horloge, stock


def _article(conn, pharmacien, code, prix_vente):
    return stock.ajouter_medicament(
        conn, code=code, nom=f"Article {code}",
        prix_achat_min=0, prix_vente_min=prix_vente,
        stock=0, utilisateur_id=pharmacien,
    )


def test_seuls_les_articles_avec_prix_recoivent_du_stock(conn, pharmacien):
    vendable = _article(conn, pharmacien, "STOCK-1", 300)
    sans_prix = _article(conn, pharmacien, "STOCK-2", 0)

    resultat = ajouter_stock.ajouter_stock(
        conn, 50, "STOCK-DEMO", "2099-12-31", utilisateur_id=pharmacien
    )

    assert resultat["articles"] == 1
    assert resultat["quantite_ajoutee"] == 50
    assert stock.obtenir_medicament(conn, vendable)["stock"] == 50
    assert stock.obtenir_medicament(conn, sans_prix)["stock"] == 0
    ligne = conn.execute("SELECT action, avant, apres FROM journal ORDER BY id DESC").fetchone()
    assert ligne["action"] == "reapprovisionnement"
    assert (ligne["avant"], ligne["apres"]) == (0, 50)


def test_option_tous_inclut_les_articles_sans_prix(conn, pharmacien):
    vendable = _article(conn, pharmacien, "STOCK-3", 300)
    sans_prix = _article(conn, pharmacien, "STOCK-4", 0)

    resultat = ajouter_stock.ajouter_stock(
        conn, 20, "STOCK-DEMO", "2099-12-31", tous=True, utilisateur_id=pharmacien
    )

    assert resultat["articles"] == 2
    assert stock.obtenir_medicament(conn, vendable)["stock"] == 20
    assert stock.obtenir_medicament(conn, sans_prix)["stock"] == 20


def test_deux_executions_ajoutent_sans_dupliquer_le_lot(conn, pharmacien):
    article = _article(conn, pharmacien, "STOCK-5", 300)

    ajouter_stock.ajouter_stock(
        conn, 50, "STOCK-DEMO", "2099-12-31", utilisateur_id=pharmacien
    )
    ajouter_stock.ajouter_stock(
        conn, 50, "STOCK-DEMO", "2099-12-31", utilisateur_id=pharmacien
    )

    assert stock.obtenir_medicament(conn, article)["stock"] == 100
    nombre = conn.execute(
        "SELECT COUNT(*) AS n FROM lots WHERE medicament_id = ?", (article,)
    ).fetchone()["n"]
    assert nombre == 1


def test_refuse_une_peremption_a_30_jours_ou_moins():
    peremption = (
        date.fromisoformat(horloge.date_porto_novo()) + timedelta(days=10)
    ).isoformat()

    with pytest.raises(ValueError, match="30 jours"):
        ajouter_stock.verifier_parametres(50, "STOCK-DEMO", peremption)


def test_prix_simulation_renseigne_vente_et_achat(conn, pharmacien):
    deja_stocke = stock.ajouter_medicament(
        conn, code="PRIX-1", nom="Déjà stocké",
        prix_achat_min=0, prix_vente_min=1_725,
        stock=50, utilisateur_id=pharmacien,
    )
    sans_prix = _article(conn, pharmacien, "PRIX-2", 0)

    resultat = ajouter_stock.ajouter_stock(
        conn, 50, "STOCK-DEMO", "2099-12-31",
        prix_simulation=True, sans_stock=True, utilisateur_id=pharmacien,
    )

    # Le prix d'achat manquant est calculé depuis le prix de vente (÷ 1,31).
    assert stock.obtenir_medicament(conn, deja_stocke)["prix_achat_min"] == 1_317
    # L'article sans prix reçoit les deux, et seulement lui reçoit du stock.
    article = stock.obtenir_medicament(conn, sans_prix)
    assert article["prix_vente_min"] > 0
    assert article["prix_achat_min"] > 0
    assert article["stock"] == 50
    assert stock.obtenir_medicament(conn, deja_stocke)["stock"] == 50
    assert resultat["articles"] == 1
    assert resultat["prix_vente"] == 1
    assert resultat["prix_achat"] == 2
    actions = [
        ligne["action"]
        for ligne in conn.execute("SELECT action FROM journal ORDER BY id DESC LIMIT 2")
    ]
    assert actions == ["reapprovisionnement", "modification_medicament"]


def test_prix_simulation_est_deterministe_et_dans_la_fourchette():
    premier = ajouter_stock._prix_vente_simulation(42, "comprimé pelliculé")
    assert premier == ajouter_stock._prix_vente_simulation(42, "comprimé pelliculé")
    assert 500 <= premier <= 10_000
    injectable = ajouter_stock._prix_vente_simulation(42, "solution injectable")
    assert 5_000 <= injectable <= 50_000
    assert ajouter_stock._prix_achat_simulation(1_310) == 1_000
