"""Import BDPM : pas de stock fictif, pas de prix français, TVA exonérée."""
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
    # lot, péremption, controle, tva, dci
    assert ligne[4] == 0          # prix d'achat
    assert ligne[5] == 0          # prix de vente : pas le prix public français
    assert ligne[6] == 0          # stock
    assert ligne[12] == -1        # exonéré
    assert ligne[11] == 0


def test_ligne_import_controle():
    ligne = ligne_import({
        "code": "1", "nom": "Morphine", "dosage": "10 mg", "forme": "ampoule",
        "controle": True, "substances": ["MORPHINE"],
    })
    assert ligne[11] == 1
    assert ligne[6] == 0
    assert ligne[12] == -1


def test_substance_controlee():
    assert est_controlee("morphine")
    assert not est_controlee("paracetamol")
