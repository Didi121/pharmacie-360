"""Les écrans du terminal se montent, avec le chrome et les raccourcis d'avant."""
from __future__ import annotations

import asyncio

import pytest

from client_terminal.ecrans.accueil import EcranAccueil
from client_terminal.ecrans.assistant import EcranAssistant
from client_terminal.ecrans.connexion import EcranConnexion
from client_terminal.ecrans.journal import EcranJournal
from client_terminal.ecrans.produits import EcranProduits
from client_terminal.ecrans.registre import EcranRegistre
from client_terminal.ecrans.stock import EcranStock
from client_terminal.ecrans.vente import EcranOrdonnance, EcranVente
from client_terminal.main import PharmacieApp

MEDICAMENTS = [
    {
        "id": 1,
        "code": "CIP-100",
        "nom": "Paracétamol 500",
        "forme": "comprimé",
        "stock": 48,
        "seuil_alerte": 10,
        "prix_vente_min": 200,
        "date_peremption": "2028-06-01",
        "liste": "2",
    },
    {
        "id": 2,
        "code": "CIP-200",
        "nom": "Amoxicilline 500",
        "forme": "gélule",
        "stock": 0,
        "seuil_alerte": 5,
        "prix_vente_min": 1500,
        "date_peremption": "2026-11-20",
        "liste": "1",
    },
]


class ApiFactice:
    """Assez de méthodes pour monter chaque écran, sans réseau."""

    def __init__(self, *, jeton: str | None, modules: list[str], permissions: list[str]) -> None:
        self.jeton = jeton
        self.modules = modules
        self.permissions = permissions
        self.nom_utilisateur = "dr.test"
        self.role = "pharmacien"

    async def sante(self) -> dict:
        return {"monnaie": {"code": "XOF", "symbole": "FCFA", "divisions": 1}}

    async def lister_medicaments(self, _recherche: str = "") -> list[dict]:
        return list(MEDICAMENTS)

    async def alertes(self) -> list[dict]:
        return [m for m in MEDICAMENTS if m["stock"] <= m["seuil_alerte"]]

    async def peremptions(self) -> list[dict]:
        return [{"id": 2, "date_peremption": "2026-11-20", "jours_restants": 9}]

    async def journal(self, **_kwargs: object) -> list[dict]:
        return []

    async def registre_controles(self, **_kwargs: object) -> list[dict]:
        return []

    def formater_prix(self, prix: int) -> str:
        return f"{prix} FCFA"


def _app(jeton: str | None = "jeton-test") -> PharmacieApp:
    app = PharmacieApp()
    app.api = ApiFactice(
        jeton=jeton,
        modules=["stock", "caisse", "tableau", "produits", "journal", "chat"],
        permissions=["entree_stock", "voir_prix_achat", "gerer_produits_controles"],
    )
    return app


def test_raccourcis_accueil_conserves() -> None:
    touches = {binding[0] for binding in EcranAccueil.BINDINGS}
    assert {"escape", "1", "2", "3", "4", "5", "6", "7", "f2", "f3", "f4", "ctrl+q"} <= touches


def test_ecrans_principaux_se_montent() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(100, 32)) as pilote:
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranConnexion)
            assert pilote.app.screen.query_one("#connexion")
            assert pilote.app.theme == "sambo"

            await pilote.app.push_screen(EcranAccueil("dr.test", "pharmacien"))
            await pilote.pause()
            accueil = pilote.app.screen
            assert isinstance(accueil, EcranAccueil)
            assert accueil.query_one("#stock")
            assert accueil.query_one("#vente")
            assert "dr.test" in accueil.query_one("#barre-etat").render().plain
            assert "pharmacien" in accueil.query_one("#barre-etat").render().plain
            assert accueil.query_one("#barre-laterale").display is True
            assert accueil.query_one("#nav-stock")

            await pilote.press("1")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranStock)
            assert pilote.app.screen.query_one("#tableau").row_count == 2
            assert "RUPTURE" in pilote.app.screen.query_one("#legende-stock").render().plain
            assert "nav-actif" in pilote.app.screen.query_one("#nav-stock").classes

            await pilote.press("escape")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranAccueil)

            for ecran_type, attente in (
                (EcranStock(en_alerte=True), EcranStock),
                (EcranVente(), EcranVente),
                (EcranProduits(), EcranProduits),
                (EcranJournal(), EcranJournal),
                (EcranRegistre(), EcranRegistre),
                (EcranAssistant(), EcranAssistant),
            ):
                await pilote.app.push_screen(ecran_type)
                await pilote.pause()
                assert isinstance(pilote.app.screen, attente)
                assert pilote.app.screen.query_one("#barre-etat")
                await pilote.app.pop_screen()
                await pilote.pause()

            await pilote.app.push_screen(EcranOrdonnance("Morphine"))
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranOrdonnance)
            assert pilote.app.screen.query_one("#valider")
            await pilote.press("escape")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranAccueil)

    asyncio.run(scenario())


def test_barre_laterale_cachee_sans_jeton_et_filtre_les_modules() -> None:
    async def scenario() -> None:
        app = _app(jeton=None)
        async with app.run_test(size=(80, 24)) as pilote:
            await pilote.pause()
            assert pilote.app.screen.query_one("#barre-laterale").display is False

        app = PharmacieApp()
        app.api = ApiFactice(jeton="jeton", modules=["caisse"], permissions=[])
        async with app.run_test(size=(80, 24)) as pilote:
            await pilote.app.push_screen(EcranAccueil("ada", "caissier"))
            await pilote.pause()
            ecran = pilote.app.screen
            assert ecran.query_one("#nav-vente")
            from textual.css.query import NoMatches

            for identifiant in ("#nav-stock", "#nav-produits", "#nav-registre", "#produits"):
                with pytest.raises(NoMatches):
                    ecran.query_one(identifiant)

    asyncio.run(scenario())


def test_palette_propose_les_modules_autorises() -> None:
    from textual.command import CommandPalette

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice(jeton="jeton", modules=["caisse", "stock"], permissions=[])
        async with app.run_test(size=(80, 24)) as pilote:
            await pilote.app.push_screen(EcranAccueil("ada", "caissier"))
            await pilote.pause()
            await pilote.press("ctrl+p")
            await pilote.pause()
            assert isinstance(pilote.app.screen, CommandPalette)
            invites = " ".join(
                str(option.prompt) for option in pilote.app.screen.query_one("CommandList").options
            )
            assert "Caisse" in invites
            assert "Stock" in invites
            assert "Produits" not in invites
            await pilote.press("escape")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranAccueil)

    asyncio.run(scenario())
