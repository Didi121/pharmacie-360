"""Tests du client terminal : l'appel « journal » (2026-11-04, issue #7).

Le client ne parle jamais à la base : on vérifie ici qu'il envoie les bons
paramètres au serveur (transport HTTP factice, aucun serveur nécessaire).
"""
import asyncio

import httpx

from client_terminal.api_client import ClientApi, ErreurApi


def _client_avec_transport(reponses: list[httpx.Response]) -> tuple[ClientApi, list[httpx.Request]]:
    """Un ClientApi branché sur un transport factice qui enregistre les requêtes."""
    requetes: list[httpx.Request] = []

    async def gestionnaire(requete: httpx.Request) -> httpx.Response:
        requetes.append(requete)
        return reponses[len(requetes) - 1]

    client = ClientApi()
    client._client = httpx.AsyncClient(
        base_url="http://serveur-test",
        transport=httpx.MockTransport(gestionnaire),
    )
    return client, requetes


def test_journal_envoie_les_parametres_de_pagination():
    async def scenario() -> None:
        entrees = [
            {"id": 2, "action": "vente", "details": "Vente n°2",
             "cree_le": "2026-11-04T10:00:00", "auteur": "dr.test"},
            {"id": 1, "action": "connexion", "details": "Connexion",
             "cree_le": "2026-11-04T09:00:00", "auteur": "dr.test"},
        ]
        client, requetes = _client_avec_transport([httpx.Response(200, json=entrees)])
        client.jeton = "jeton-test"
        resultat = await client.journal(
            auteur="dr.test", action="vente", limite=100, decalage=200
        )
        assert resultat == entrees
        requete = requetes[0]
        assert requete.url.path == "/api/journal"
        assert dict(requete.url.params) == {
            "auteur": "dr.test", "action": "vente", "limite": "100", "decalage": "200",
        }
        assert requete.headers["Authorization"] == "Bearer jeton-test"

    asyncio.run(scenario())


def test_journal_propage_les_erreurs_du_serveur():
    async def scenario() -> None:
        client, _ = _client_avec_transport(
            [httpx.Response(403, json={"detail": "Module non accordé."})]
        )
        try:
            await client.journal()
        except ErreurApi as exc:
            assert "403" in str(exc) and "Module non accordé" in str(exc)
        else:
            raise AssertionError("ErreurApi attendue.")

    asyncio.run(scenario())
