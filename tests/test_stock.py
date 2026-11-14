"""Tests du stock (STO-01 à STO-12) — voir plan-tests.md."""
import pytest

from serveur.core import stock, ventes


# Prix public : arrondi au franc de l'achat × 1,31 (calcul entier).
def test_prix_public_coefficient_131():
    assert stock.prix_public(0) == 0
    assert stock.prix_public(100) == 131
    assert stock.prix_public(1000) == 1310
    assert stock.prix_public(1) == 1          # (131 + 50) // 100
    assert stock.prix_public(2) == 3          # (262 + 50) // 100


def test_ajout_sans_prix_vente_calcule_le_public(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="PPV-1", nom="Amoxi", prix_achat_min=1000, prix_vente_min=0,
        utilisateur_id=pharmacien,
    )
    assert stock.obtenir_medicament(conn, identifiant)["prix_vente_min"] == 1310


def test_ajout_prix_vente_explicite_conserve(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="PPV-2", nom="Para", prix_achat_min=150, prix_vente_min=300,
        utilisateur_id=pharmacien,
    )
    assert stock.obtenir_medicament(conn, identifiant)["prix_vente_min"] == 300


def test_modifier_achat_recalcule_le_public(conn, pharmacien, paracetamol):
    medicament = stock.modifier_medicament(
        conn, paracetamol, prix_achat_min=1000, utilisateur_id=pharmacien
    )
    assert medicament["prix_vente_min"] == 1310


# STO-01 : ajouter puis relire un médicament, tous les champs sont corrects.
def test_ajout_et_obtention(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn,
        code="CIP-001",
        nom="Aspirine",
        dosage="500 mg",
        forme="comprimé",
        prix_achat_min=120,
        prix_vente_min=250,
        stock=30,
        seuil_alerte=5,
        utilisateur_id=pharmacien,
    )
    medicament = stock.obtenir_medicament(conn, identifiant)
    assert medicament["code"] == "CIP-001"
    assert medicament["nom"] == "Aspirine"
    assert medicament["dosage"] == "500 mg"
    assert medicament["forme"] == "comprimé"
    assert medicament["prix_achat_min"] == 120
    assert medicament["prix_vente_min"] == 250
    assert medicament["stock"] == 30
    assert medicament["seuil_alerte"] == 5


# STO-02 : refus d'un code déjà utilisé.
def test_code_duplique(conn, paracetamol):
    with pytest.raises(stock.ErreurStock, match="déjà utilisé"):
        stock.ajouter_medicament(conn, code="CIP-TEST-001", nom="Autre")


# STO-03 : refus des valeurs invalides (négatifs, booléens, champs vides).
@pytest.mark.parametrize("champ,valeur", [
    ("prix_achat_min", -1),
    ("prix_vente_min", -5),
    ("stock", -3),
    ("seuil_alerte", -1),
    ("prix_vente_min", True),  # un booléen n'est pas un prix
])
def test_validation_champs_invalides(conn, champ, valeur):
    with pytest.raises(stock.ErreurStock):
        stock.ajouter_medicament(conn, code="CIP-X", nom="Test", **{champ: valeur})


def test_validation_code_et_nom_vides(conn):
    with pytest.raises(stock.ErreurStock, match="code"):
        stock.ajouter_medicament(conn, code="   ", nom="Test")
    with pytest.raises(stock.ErreurStock, match="nom"):
        stock.ajouter_medicament(conn, code="CIP-X", nom="")


# STO-04 : modifier des champs puis relire.
def test_modification(conn, pharmacien, paracetamol):
    medicament = stock.modifier_medicament(
        conn, paracetamol, prix_vente_min=350, utilisateur_id=pharmacien
    )
    assert medicament["prix_vente_min"] == 350
    assert medicament["stock"] == 50
    assert medicament["nom"] == "Paracétamol"      # inchangé
    assert medicament["prix_achat_min"] == 150     # inchangé
    assert medicament["modifie_le"]                # la date de modification est renseignée


# STO-05 : modifier un identifiant inexistant.
def test_modification_inconnu(conn):
    with pytest.raises(stock.MedicamentIntrouvable):
        stock.modifier_medicament(conn, 9999, nom="X")


# STO-06 : supprimer puis relire.
def test_suppression(conn, pharmacien, paracetamol):
    stock.supprimer_medicament(conn, paracetamol, utilisateur_id=pharmacien)
    with pytest.raises(stock.MedicamentIntrouvable):
        stock.obtenir_medicament(conn, paracetamol)


# STO-07 : supprimer un médicament déjà vendu est refusé (l'historique est protégé).
def test_suppression_avec_ventes(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien
    )
    with pytest.raises(stock.ErreurStock, match="ventes enregistrées"):
        stock.supprimer_medicament(conn, paracetamol)


# STO-08 : la recherche par nom ou par code filtre correctement.
def test_recherche(conn, pharmacien):
    stock.ajouter_medicament(conn, code="CIP-001", nom="Paracétamol", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="CIP-002", nom="Ibuprofène", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="CIP-003", nom="Amoxicilline", utilisateur_id=pharmacien)
    assert [m["nom"] for m in stock.lister_medicaments(conn, recherche="céta")] == ["Paracétamol"]
    assert [m["nom"] for m in stock.lister_medicaments(conn, recherche="cip-002")] == ["Ibuprofène"]
    assert len(stock.lister_medicaments(conn)) == 3


def test_liste_choix_sans_stock(conn, pharmacien):
    stock.ajouter_medicament(conn, code="CHOIX-1", nom="Zinc", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="CHOIX-2", nom="Aspirine", utilisateur_id=pharmacien)
    choix = stock.lister_medicaments_choix(conn)
    assert [c["nom"] for c in choix] == ["Aspirine", "Zinc"]


# La liste peut être bornée : les écrans de saisie ne chargent pas toute la base.
def test_liste_limitee(conn, pharmacien, paracetamol):
    stock.ajouter_medicament(conn, code="LIM-1", nom="Alpha", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="LIM-2", nom="Bêta", utilisateur_id=pharmacien)
    assert len(stock.lister_medicaments(conn, limite=1)) == 1
    assert len(stock.lister_medicaments(conn, limite=2)) == 2
    # 0 = pas de limite (comportement historique, utile aux exports).
    assert len(stock.lister_medicaments(conn, limite=0)) == 3


# STO-09 : seuls les médicaments au seuil d'alerte (ou en dessous) sont listés.
def test_alertes(conn, pharmacien):
    stock.ajouter_medicament(conn, code="A", nom="Bas", stock=2, seuil_alerte=5, utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="B", nom="Haut", stock=50, seuil_alerte=5, utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="C", nom="Limite", stock=5, seuil_alerte=5, utilisateur_id=pharmacien)
    assert [m["nom"] for m in stock.lister_alertes(conn)] == ["Bas", "Limite"]


# STO-10 : le réapprovisionnement augmente le stock et est journalisé.
def test_reapprovisionnement(conn, pharmacien, paracetamol):
    medicament = stock.reapprovisionner(
        conn, paracetamol, 20, utilisateur_id=pharmacien,
        numero_lot="LOT-R1", date_peremption="2028-01-01",
    )
    assert medicament["stock"] == 70
    entree = conn.execute(
        "SELECT * FROM journal WHERE action = 'reapprovisionnement'"
    ).fetchone()
    assert entree is not None
    assert "+20" in entree["details"]


# STO-11 : chaque action (ajout, modification, suppression) laisse une trace d'audit.
def test_journal_actions(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="J1", nom="Journalisé", utilisateur_id=pharmacien
    )
    stock.modifier_medicament(conn, identifiant, prix_vente_min=100, utilisateur_id=pharmacien)
    stock.supprimer_medicament(conn, identifiant, utilisateur_id=pharmacien)
    actions = [ligne["action"] for ligne in conn.execute("SELECT action FROM journal ORDER BY id")]
    assert actions == ["ajout_medicament", "modification_medicament", "suppression_medicament"]


# STO-12 : la liste est triée par nom, insensible à la casse.
def test_liste_triee_par_nom(conn, pharmacien):
    stock.ajouter_medicament(conn, code="1", nom="zèbre", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="2", nom="Ananas", utilisateur_id=pharmacien)
    stock.ajouter_medicament(conn, code="3", nom="mangue", utilisateur_id=pharmacien)
    noms = [m["nom"] for m in stock.lister_medicaments(conn)]
    assert noms == ["Ananas", "mangue", "zèbre"]


# Bonus (E27) : la valeur du stock au prix d'achat courant (unité mineure = FCFA).
def test_valeur_stock_achat(conn, pharmacien, paracetamol):
    assert stock.valeur_stock_achat(conn) == 7500   # 50 × 150, base sinon vide
    stock.ajouter_medicament(
        conn, code="CIP-002", nom="Amoxicilline", prix_achat_min=900, stock=20,
        utilisateur_id=pharmacien,
    )
    stock.ajouter_medicament(
        conn, code="CIP-003", nom="Vitamine C", prix_achat_min=600, stock=0,
        utilisateur_id=pharmacien,
    )
    # 50 × 150 + 20 × 900 + 0 × 600 : le produit sans stock ne compte pas.
    assert stock.valeur_stock_achat(conn) == 7500 + 18000
    # Un article dont le prix d'achat vient d'être modifié est valorisé au
    # nouveau prix (prix d'achat courant) : cohérent avec les marges figées.
    stock.modifier_medicament(
        conn, paracetamol, prix_achat_min=200, utilisateur_id=pharmacien
    )
    assert stock.valeur_stock_achat(conn) == 50 * 200 + 18000
