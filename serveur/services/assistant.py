"""Assistant IA : une interface unique, des modèles interchangeables.

Principe (plan §7) : le modèle ne reçoit JAMAIS plus que ce qui est explicitement
autorisé — la question posée + une liste blanche de contexte (code, nom, stock,
seuil d'alerte). Jamais de prix, jamais de données personnelles, jamais
d'historique de ventes.

Fournisseurs :
- « aucun » (défaut) : l'assistant répond qu'il n'est pas configuré.
- « ollama » : modèle local gratuit (les données restent sur la machine).
- Un modèle cloud pourra être ajouté plus tard : UN seul fichier à modifier.
"""
from __future__ import annotations

import sqlite3
from typing import Protocol

import httpx

from ..core import config, stock


class Assistant(Protocol):
    """Le contrat que tout modèle doit respecter."""

    async def repondre(self, question: str, contexte: str) -> str:
        """Répond à la question, en tenant compte du contexte autorisé."""
        ...


def construire_contexte(conn: sqlite3.Connection) -> str:
    """La LISTE BLANCHE : uniquement code, nom, stock et seuil d'alerte.

    Aucun prix, aucune donnée personnelle, aucun historique de vente.
    """
    # Le stock affiché est la somme des lots. La colonne medicaments.stock
    # n'est plus tenue à jour (entrée, vente, inventaire n'y écrivent plus) :
    # la lire ici faisait dire à l'assistant le stock d'ouverture, pas le stock réel.
    stock_lots = stock._stock_lots("medicaments")
    lignes = conn.execute(
        f"""
        SELECT code, nom, {stock_lots} AS stock, seuil_alerte
        FROM medicaments
        ORDER BY nom COLLATE NOCASE
        LIMIT 200
        """
    ).fetchall()
    if not lignes:
        return "(le stock est vide)"
    return "\n".join(
        f"- {ligne['nom']} ({ligne['code']}) : stock {ligne['stock']} (alerte sous {ligne['seuil_alerte']})"
        for ligne in lignes
    )


class AssistantInactif:
    """Réponse par défaut quand aucun modèle n'est configuré."""

    async def repondre(self, question: str, contexte: str) -> str:
        return (
            "L'assistant IA n'est pas configuré. Pour l'activer : installer Ollama, "
            "puis définir PHARMACIE_IA_FOURNISSEUR=ollama dans .env et redémarrer le serveur."
        )


class AssistantOllama:
    """Un modèle local via Ollama (http://localhost:11434 par défaut)."""

    def __init__(self, modele: str, url: str) -> None:
        self.modele = modele
        self.url = url.rstrip("/")

    async def repondre(self, question: str, contexte: str) -> str:
        instructions = (
            "Tu es l'assistant d'une pharmacie. Réponds en français, de façon concise "
            "et utile. Voici la liste des médicaments en stock (sans les prix) :\n"
            + contexte
        )
        async with httpx.AsyncClient(timeout=60.0) as client:
            reponse = await client.post(
                f"{self.url}/api/chat",
                json={
                    "model": self.modele,
                    "messages": [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": question},
                    ],
                    "stream": False,
                },
            )
        reponse.raise_for_status()
        return reponse.json()["message"]["content"]


def creer_assistant() -> Assistant:
    """L'usine : choisit le modèle selon la configuration.

    Changer de modèle ne demande JAMAIS de toucher au reste du code.
    """
    if config.IA_FOURNISSEUR == "ollama":
        return AssistantOllama(config.IA_MODELE, config.IA_URL)
    return AssistantInactif()
