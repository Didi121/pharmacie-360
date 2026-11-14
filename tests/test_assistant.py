"""Tests de l'assistant IA (bonus — hors plan des 76 tests).

Ils vérifient ce qui est vérifiable sans Ollama : la liste blanche (jamais de
prix ni de données personnelles), la réponse par défaut, et la route de chat
avec un modèle factice.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite, stock
from serveur.main import app
from serveur.services import assistant


# --- Liste blanche ----------------------------------------------------------

def test_contexte_sans_prix_ni_donnees_personnelles(conn, pharmacien):
    """Le contexte envoyé au modèle ne contient ni prix ni informations personnelles."""
    stock.ajouter_medicament(
        conn, code="CIP-001", nom="Paracétamol", prix_achat_min=150,
        prix_vente_min=300, stock=10, seuil_alerte=5, utilisateur_id=pharmacien,
    )
    contexte = assistant.construire_contexte(conn)
    assert "Paracétamol" in contexte
    assert "CIP-001" in contexte
    assert "stock 10" in contexte
    assert "300" not in contexte          # aucun prix de vente
    assert "150" not in contexte          # aucun prix d'achat
    assert "prix" not in contexte.lower()
    assert "dr.test" not in contexte      # aucun nom d'utilisateur


def test_contexte_lit_le_stock_des_lots_pas_la_colonne_figee(conn, pharmacien):
    """Après une vente, l'assistant doit voir le stock restant (somme des lots).

    La colonne medicaments.stock reste au stock d'ouverture : les entrées,
    ventes et inventaires n'y écrivent plus. La lire envoyait un stock faux
    au modèle.
    """
    from serveur.core import ventes

    identifiant = stock.ajouter_medicament(
        conn, code="CIP-LOT", nom="Ibuprofène", prix_achat_min=100,
        prix_vente_min=250, stock=10, seuil_alerte=2, utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 4}], pharmacien
    )
    contexte = assistant.construire_contexte(conn)
    assert "stock 6" in contexte
    assert "stock 10" not in contexte


def test_assistant_inactif():
    """Sans configuration, la réponse explique comment activer le modèle."""
    reponse = asyncio.run(assistant.AssistantInactif().repondre("bonjour", ""))
    assert "pas configuré" in reponse


# --- Route /api/assistant/chat ----------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_assistant.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


class FauxAssistant:
    """Un modèle factice : répond sans réseau, sans Ollama."""

    async def repondre(self, question: str, contexte: str) -> str:
        return f"réponse factice à « {question} » (contexte : {len(contexte)} caractères)"


def _jeton(client) -> str:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "dr.ia", "motdepasse123", "pharmacien")
    finally:
        conn.close()
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.ia", "mot_de_passe": "motdepasse123"},
    )
    return reponse.json()["jeton"]


def test_chat_sans_jeton(client):
    reponse = client.post("/api/assistant/chat", json={"question": "bonjour"})
    assert reponse.status_code == 401


def test_chat_avec_modele_factice(client, monkeypatch):
    monkeypatch.setattr(assistant, "creer_assistant", lambda: FauxAssistant())
    entetes = {"Authorization": f"Bearer {_jeton(client)}"}
    reponse = client.post(
        "/api/assistant/chat", headers=entetes, json={"question": "Avons-nous du paracétamol ?"}
    )
    assert reponse.status_code == 200
    assert "réponse factice" in reponse.json()["reponse"]
    assert reponse.json()["fournisseur"] == "aucun"


def test_chat_par_defaut_repond_configure(client):
    entetes = {"Authorization": f"Bearer {_jeton(client)}"}
    reponse = client.post(
        "/api/assistant/chat", headers=entetes, json={"question": "Bonjour"}
    )
    assert reponse.status_code == 200
    assert "pas configuré" in reponse.json()["reponse"]
