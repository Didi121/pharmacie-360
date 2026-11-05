"""Tests des ventes (VEN-01 à VEN-10) — voir plan-tests.md."""
import sqlite3
from datetime import datetime

import pytest

from serveur.core import horloge, partenaires, stock, ventes
from serveur.core.base_donnees import transaction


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
    # Valeur du stock au prix d'achat : 50 boîtes × 150 FCFA.
    assert stats["valeur_stock_achat_min"] == 7500
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien)
    stats = ventes.statistiques(conn)
    assert stats["nb_ventes_jour"] == 1
    assert stats["total_ventes_jour_min"] == 600
    assert stats["marge_jour_min"] == 300          # 2 × (300 - 150)
    # Après la vente, il reste 48 boîtes : la valeur du stock suit le stock.
    assert stats["valeur_stock_achat_min"] == 48 * 150


# VEN-10 : chaque vente est tracée dans le journal d'audit.
def test_vente_journalisee(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    entree = conn.execute("SELECT * FROM journal WHERE action = 'vente'").fetchone()
    assert entree is not None
    assert "Vente n°1" in entree["details"]


# Bonus (revue) : la création d'un client rejoint la transaction de la vente.
# Si la transaction est annulée, le client ne doit PAS rester en base (tout ou rien).
def test_client_annule_avec_la_transaction(conn, pharmacien):
    with pytest.raises(RuntimeError, match="panne simulée"):
        with transaction(conn):
            partenaires.trouver_ou_creer_client(
                conn, "Client éphémère", "0600000000", utilisateur_id=pharmacien
            )
            raise RuntimeError("panne simulée")
    assert conn.execute("SELECT COUNT(*) AS n FROM clients").fetchone()["n"] == 0
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM journal WHERE action = 'ajout_client'"
        ).fetchone()["n"] == 0
    )


# Bonus (revue) : quand la transaction est validée, le client est bien créé,
# journalisé, et rattaché à la vente.
def test_client_valide_avec_la_vente(conn, pharmacien, paracetamol):
    vente = ventes.enregistrer_vente(
        conn,
        [{"medicament_id": paracetamol, "quantite": 1}],
        pharmacien,
        client_nom="Mme Koné",
        client_telephone="0700000000",
    )
    assert vente["client_nom"] == "Mme Koné"
    assert vente["client_telephone"] == "0700000000"
    assert conn.execute("SELECT COUNT(*) AS n FROM clients").fetchone()["n"] == 1
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM journal WHERE action = 'ajout_client'"
        ).fetchone()["n"] == 1
    )


# --- Issue #12 (chantier B, PR 1) : verrou et garde contre le stock négatif ---

def test_vente_garde_stock_insuffisant_n_ecrit_rien(conn, pharmacien, paracetamol):
    """La garde « stock >= quantité » refuse la vente sans rien écrire.

    Même résultat que la vérification d'avant (VEN-04), mais c'est désormais
    l'UPDATE lui-même qui refuse : le stock ne peut jamais devenir négatif,
    même si deux caisses vendent en même temps.
    """
    with pytest.raises(ventes.ErreurVente, match="Stock insuffisant"):
        ventes.enregistrer_vente(
            conn, [{"medicament_id": paracetamol, "quantite": 51}], pharmacien
        )
    # Tout a été annulé : stock intact, aucune vente, aucune trace d'audit.
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 50
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0
    assert (
        conn.execute("SELECT COUNT(*) AS n FROM journal WHERE action = 'vente'")
        .fetchone()["n"] == 0
    )


def test_vente_garde_sur_le_dernier_article(conn, pharmacien, paracetamol):
    """Une vente qui épuise exactement le stock passe (garde inclusive)."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 50}], pharmacien
    )
    assert vente["total_min"] == 50 * 300
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 0


def test_vente_verrou_immediat_bloque_la_seconde_caisse(conn, pharmacien, paracetamol):
    """La vente prend le verrou d'écriture DÈS le début (BEGIN IMMEDIATE).

    Pendant qu'une autre connexion détient le verrou, la vente échoue
    immédiatement sans rien écrire ; une fois le verrou libéré, elle passe.
    """
    chemin = conn.execute("PRAGMA database_list").fetchone()["file"]
    autre = sqlite3.connect(chemin, timeout=0.2)
    autre.row_factory = sqlite3.Row
    caisse = sqlite3.connect(chemin, timeout=0.2)
    caisse.row_factory = sqlite3.Row
    caisse.execute("PRAGMA foreign_keys=ON")
    try:
        autre.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked|busy"):
            ventes.enregistrer_vente(
                caisse, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
            )
        autre.rollback()  # la première caisse libère le verrou
        vente = ventes.enregistrer_vente(
            caisse, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
        )
        assert vente["total_min"] == 300
    finally:
        autre.close()
        caisse.close()
    assert stock.obtenir_medicament(conn, paracetamol)["stock"] == 49


def test_vente_utilise_la_garde_sql(conn, pharmacien, paracetamol):
    """La sortie de stock passe par l'UPDATE gardé (quantite >= ?) demandé par l'issue."""
    requetes: list[str] = []

    class ConnexionTrace(sqlite3.Connection):
        def execute(self, *args, **kwargs):  # type: ignore[override]
            requetes.append(args[0] if args else kwargs.get("sql", ""))
            return super().execute(*args, **kwargs)

    chemin = conn.execute("PRAGMA database_list").fetchone()["file"]
    trace = sqlite3.connect(chemin, timeout=0.2, factory=ConnexionTrace)
    trace.row_factory = sqlite3.Row
    trace.execute("PRAGMA foreign_keys=ON")
    try:
        ventes.enregistrer_vente(
            trace, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
        )
    finally:
        trace.close()
    sorties = [
        r for r in requetes
        if "lots" in r and "quantite = quantite - ?" in r
    ]
    assert len(sorties) == 1
    assert "quantite >= ?" in sorties[0]


# --- Issue #14 (chantier D) : le jour de caisse suit l'horloge Africa/Porto-Novo ---
def test_statistiques_jour_de_l_horloge(conn, pharmacien, paracetamol, monkeypatch):
    """Les statistiques du jour suivent l'horloge locale, pas l'heure UTC de SQLite."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    # Le jour de caisse local de la vente, dérivé de SA date (stockée en UTC).
    jour_local = horloge.date_porto_novo(datetime.fromisoformat(vente["cree_le"]))
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2030-01-01")
    stats = ventes.statistiques(conn)
    assert stats["nb_ventes_jour"] == 0
    assert stats["total_ventes_jour_min"] == 0
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: jour_local)
    stats = ventes.statistiques(conn)
    assert stats["nb_ventes_jour"] == 1
    assert stats["total_ventes_jour_min"] == 300


def test_vente_de_23h30_utc_compte_pour_le_lendemain_local(conn, pharmacien, paracetamol, monkeypatch):
    """Le scénario exact de l'issue : entre minuit et 1 h à Porto-Novo.

    La vente est enregistrée à 23 h 30 UTC le 1er janvier (donc 00 h 30 locale
    le 2 janvier). Elle doit compter pour le jour de caisse du 2 janvier,
    pas pour la veille.
    """
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien,
        mode_paiement="especes",
    )
    conn.execute("UPDATE ventes SET cree_le = ? WHERE id = ?",
                 ("2026-01-01 23:30:00", vente["id"]))
    conn.commit()
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-01-02")
    stats = ventes.statistiques(conn)
    assert stats["nb_ventes_jour"] == 1
    assert stats["total_ventes_jour_min"] == 600
    rapport = ventes.rapport_caisse(conn)
    assert rapport["nb_ventes_jour"] == 1
    assert rapport["modes"]["especes"] == {"nombre": 1, "total_min": 600}
    # La veille, en heure locale, cette vente n'existe pas.
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2026-01-01")
    assert ventes.statistiques(conn)["nb_ventes_jour"] == 0
    assert ventes.rapport_caisse(conn)["nb_ventes_jour"] == 0


def test_rapport_caisse_jour_de_l_horloge(conn, pharmacien, paracetamol, monkeypatch):
    """Le rapport de caisse du jour suit lui aussi l'horloge locale."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien,
        mode_paiement="especes",
    )
    jour_local = horloge.date_porto_novo(datetime.fromisoformat(vente["cree_le"]))
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: "2030-01-01")
    rapport = ventes.rapport_caisse(conn)
    assert rapport["nb_ventes_jour"] == 0
    assert rapport["modes"]["especes"] == {"nombre": 0, "total_min": 0}
    monkeypatch.setattr(horloge, "date_porto_novo", lambda: jour_local)
    rapport = ventes.rapport_caisse(conn)
    assert rapport["nb_ventes_jour"] == 1
    assert rapport["modes"]["especes"] == {"nombre": 1, "total_min": 600}
