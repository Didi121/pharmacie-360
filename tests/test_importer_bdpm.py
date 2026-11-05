"""Import BDPM : pas de stock fictif, pas de prix français, TVA exonérée.

Chantier F : la colonne importée est désormais la classification `liste`
(« stupéfiants » si la composition contient une substance contrôlée connue,
sinon vide — décision utilisateur : à classer plus tard).
"""
from scripts.importer_bdpm import est_controlee, ligne_import


def test_ligne_import_sans_stock_ni_prix_francais():
    ligne = ligne_import({
        "code": "3400930000001",
        "nom": "DOLIPRANE",
        "dosage": "1000 mg",
        "forme": "comprimé",
        "controle": False,
        "substances": ["PARACETAMOL"],
    })
    # code, nom, dosage, forme, achat, vente, stock, seuil, fournisseur,
    # lot, péremption, liste, tva, dci
    assert ligne[4] == 0          # prix d'achat
    assert ligne[5] == 0          # prix de vente : pas le prix public français
    assert ligne[6] == 0          # stock
    assert ligne[12] == -1        # exonéré
    assert ligne[11] == ""        # pas de substance contrôlée → liste vide


def test_ligne_import_stupefiant():
    ligne = ligne_import({
        "code": "1", "nom": "Morphine", "dosage": "10 mg", "forme": "ampoule",
        "controle": True, "substances": ["MORPHINE"],
    })
    assert ligne[11] == "stupéfiants"
    assert ligne[6] == 0
    assert ligne[12] == -1


def test_substance_controlee():
    assert est_controlee("morphine")
    assert not est_controlee("paracetamol")
