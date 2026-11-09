"""Tests du client terminal : l'appel « journal » (2026-11-04, issue #7)
et le champ TVA de l'écran produits (chantier G, issue #17).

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


def test_ecran_produits_tva_vide_vaut_exonere_et_moins_un_est_saisissable():
    """Chantier G : le champ TVA vide envoie -1 (exonéré), et « -1 » se saisit
    au clavier (le champ n'acceptait avant que des chiffres)."""

    class ApiFactice:
        """Un client API factice : l'écran produits lit une liste vide."""

        async def sante(self) -> dict:
            return {"code": "XOF", "symbole": "FCFA", "divisions": 1}

        async def lister_medicaments(self, _recherche: str = "") -> list:
            return []

        def formater_prix(self, prix: int) -> str:
            return f"{prix} FCFA"

    async def scenario() -> None:
        from textual.widgets import Input

        from client_terminal.ecrans.produits import EcranProduits
        from client_terminal.main import PharmacieApp

        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranProduits())
            await pilote.pause()
            ecran = pilote.app.screen  # l'écran actif (tout en haut de la pile)
            champ = ecran.query_one("#p-tva", Input)
            # Champ vide : le formulaire envoie -1 (exonéré), plus 0.
            champ.value = ""
            assert ecran._champs_formulaire()["tva_taux"] == -1
            # La saisie « -1 » est acceptée au clavier (restrict mis à jour).
            champ.focus()
            await pilote.pause()
            await pilote.press("-", "1")
            assert champ.value == "-1"
            assert ecran._champs_formulaire()["tva_taux"] == -1

    asyncio.run(scenario())


def test_ecran_produits_modification_n_envoie_pas_le_stock():
    """Enregistrer une fiche existante n'envoie pas le stock (le serveur le refuserait).

    Le champ reste affiché, figé. « Nouvelle fiche » le rend de nouveau saisissable
    pour le lot d'ouverture.
    """

    class ApiFactice:
        async def sante(self) -> dict:
            return {"code": "XOF", "symbole": "FCFA", "divisions": 1}

        async def lister_medicaments(self, _recherche: str = "") -> list:
            return []

        def formater_prix(self, prix: int) -> str:
            return f"{prix} FCFA"

    async def scenario() -> None:
        from textual.widgets import Input

        from client_terminal.ecrans.produits import EcranProduits
        from client_terminal.main import PharmacieApp

        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranProduits())
            await pilote.pause()
            ecran = pilote.app.screen
            ecran._remplir_formulaire({
                "code": "CIP-1",
                "nom": "Para",
                "prix_achat_min": 100,
                "prix_vente_min": 131,
                "stock": 50,
                "seuil_alerte": 5,
                "liste": "1",
                "tva_taux": 18,
            })
            ecran.query_one("#p-nom", Input).value = "Para modifié"
            champs = ecran._champs_formulaire(pour_modification=True)
            assert "stock" not in champs
            assert champs["nom"] == "Para modifié"
            assert champs["liste"] == "1"
            assert champs["tva_taux"] == 18
            assert ecran.query_one("#p-stock", Input).disabled is True

            ecran._vider_formulaire()
            ecran.query_one("#p-code", Input).value = "CIP-2"
            ecran.query_one("#p-nom", Input).value = "Neuf"
            ecran.query_one("#p-stock", Input).value = "4"
            creation = ecran._champs_formulaire()
            assert creation["stock"] == 4
            assert ecran.query_one("#p-stock", Input).disabled is False

    asyncio.run(scenario())


def test_ecran_stock_propose_la_tva_de_ligne():
    """L'entrée au PC envoie le taux de la ligne : produit, exonéré, ou saisi."""

    class ApiFactice:
        permissions = ["entree_stock", "voir_prix_achat"]

        async def sante(self) -> dict:
            return {"monnaie": {"code": "XOF", "symbole": "FCFA", "divisions": 1}}

        async def lister_medicaments(self, _recherche: str = "") -> list:
            return []

        def formater_prix(self, prix: int) -> str:
            return f"{prix} FCFA"

    async def scenario() -> None:
        from textual.widgets import Input, Select

        from client_terminal.ecrans.stock import EcranStock
        from client_terminal.main import PharmacieApp

        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranStock())
            await pilote.pause()
            ecran = pilote.app.screen
            assert ecran._tva_ligne() is None
            ecran.query_one("#tva-mode", Select).value = "exonere"
            assert ecran._tva_ligne() == -1
            ecran.query_one("#tva-mode", Select).value = "explicite"
            ecran.query_one("#tva-taux", Input).value = "5"
            assert ecran._tva_ligne() == 5
            ecran.query_one("#tva-taux", Input).value = ""
            try:
                ecran._tva_ligne()
            except ValueError as exc:
                assert "1 et 100" in str(exc)
            else:
                raise AssertionError("Un taux vide doit être refusé.")

    asyncio.run(scenario())


def test_reapprovisionner_envoie_la_tva_de_ligne():
    async def scenario() -> None:
        import json

        client, requetes = _client_avec_transport([
            httpx.Response(200, json={"nom": "Para"}),
            httpx.Response(200, json={"nom": "Para"}),
        ])
        client.jeton = "jeton-test"
        await client.reapprovisionner(
            3, 2, numero_lot="L", date_peremption="2028-01-01", tva_ligne=-1,
        )
        assert json.loads(requetes[0].content)["tva_ligne"] == -1
        await client.reapprovisionner(
            3, 2, numero_lot="L2", date_peremption="2028-01-01",
        )
        assert "tva_ligne" not in json.loads(requetes[1].content)

    asyncio.run(scenario())


def test_menu_terminal_suit_les_modules_pas_le_role():
    """Les cases cochées ouvrent le menu, y compris pour un assistant ou un caissier."""

    class ApiFactice:
        def __init__(self, modules: list[str]) -> None:
            self.modules = modules
            self.permissions: list[str] = []

        async def sante(self) -> dict:
            return {"monnaie": {"code": "XOF", "symbole": "FCFA", "divisions": 1}}

        async def lister_medicaments(self, _recherche: str = "") -> list:
            return []

        async def alertes(self) -> list:
            return []

        def formater_prix(self, prix: int) -> str:
            return f"{prix} FCFA"

    async def scenario() -> None:
        from textual.css.query import NoMatches

        from client_terminal.ecrans.accueil import EcranAccueil
        from client_terminal.ecrans.assistant import EcranAssistant
        from client_terminal.ecrans.produits import EcranProduits
        from client_terminal.main import PharmacieApp

        app = PharmacieApp()
        app.api = ApiFactice(["produits", "caisse", "tableau", "chat"])
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranAccueil("assi", "assistant"))
            await pilote.pause()
            ecran = pilote.app.screen
            assert ecran.query_one("#produits")
            assert ecran.query_one("#alertes")
            assert ecran.query_one("#assistant")
            await pilote.press("4")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranProduits)

        app = PharmacieApp()
        app.api = ApiFactice(["stock", "caisse", "comptes"])
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranAccueil("caisse", "caissier"))
            await pilote.pause()
            ecran = pilote.app.screen
            for identifiant in ("#produits", "#alertes", "#assistant"):
                try:
                    ecran.query_one(identifiant)
                except NoMatches:
                    continue
                raise AssertionError(f"{identifiant} ne doit pas être au menu")
            await pilote.press("4")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranAccueil)

        app = PharmacieApp()
        app.api = ApiFactice(["stock", "caisse", "tableau", "chat"])
        async with app.run_test() as pilote:
            await pilote.app.push_screen(EcranAccueil("caisse", "caissier"))
            await pilote.pause()
            ecran = pilote.app.screen
            assert ecran.query_one("#alertes")
            assert ecran.query_one("#assistant")
            await pilote.press("7")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranAssistant)

    asyncio.run(scenario())
