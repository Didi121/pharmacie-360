"""Équipements communs à tous les tests : base temporaire isolée.

Chaque test travaille sur SA propre base (fichier temporaire supprimé ensuite),
jamais sur les données réelles (serveur/data/).
"""
import pytest

from serveur.core import base_donnees, securite, stock


@pytest.fixture(autouse=True)
def reinitialiser_securite():
    """Le compteur anti force-brute est global : on le remet à zéro entre les tests."""
    securite._ECHECS.clear()
    yield
    securite._ECHECS.clear()


@pytest.fixture
def conn(tmp_path):
    """Une connexion sur une base temporaire, fermée à la fin du test."""
    chemin = tmp_path / "test.db"
    base_donnees.initialiser_base(chemin)
    connexion = base_donnees.connexion(chemin)
    yield connexion
    connexion.close()


@pytest.fixture
def pharmacien(conn) -> int:
    """L'identifiant d'un compte pharmacien de test."""
    return securite.creer_utilisateur(conn, "dr.test", "motdepasse123", "pharmacien")


@pytest.fixture
def vendeur(conn) -> int:
    """L'identifiant d'un compte vendeur de test."""
    return securite.creer_utilisateur(conn, "vendeur.test", "motdepasse123", "vendeur")


@pytest.fixture
def paracetamol(conn, pharmacien) -> int:
    """Un médicament de démonstration (50 en stock, alerte sous 5)."""
    return stock.ajouter_medicament(
        conn,
        code="CIP-TEST-001",
        nom="Paracétamol",
        dosage="500 mg",
        forme="comprimé",
        prix_achat_min=150,
        prix_vente_min=300,
        stock=50,
        seuil_alerte=5,
        utilisateur_id=pharmacien,
    )
