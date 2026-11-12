"""Les écrans du terminal se montent, avec le chrome et les raccourcis d'avant."""
from __future__ import annotations

import asyncio

import pytest
from textual.coordinate import Coordinate
from textual.widgets import DataTable, Select

from client_terminal.ecrans.accueil import EcranAccueil
from client_terminal.ecrans.assistant import EcranAssistant
from client_terminal.ecrans.commandes import EcranCommandes, EcranReceptionCommande
from client_terminal.ecrans.comptes import EcranComptes
from client_terminal.ecrans.connexion import EcranConnexion
from client_terminal.ecrans.journal import EcranJournal
from client_terminal.ecrans.produits import EcranProduits
from client_terminal.ecrans.registre import EcranRegistre
from client_terminal.ecrans.stock import EcranStock
from client_terminal.ecrans.vente import EcranOrdonnance, EcranVente
from client_terminal.ecrans.ventes import EcranVentes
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
        "nom": "Amoxicilline 500 mg — gélules (boîte de 20)",
        "forme": "gélule",
        "stock": 0,
        "seuil_alerte": 5,
        "prix_vente_min": 1500,
        "date_peremption": "2026-11-20",
        "liste": "1",
    },
]


COMMANDES = [
    {
        "id": 12,
        "statut": "envoyee",
        "cree_le": "2026-11-11T08:00:00",
        "envoye_le": "2026-11-11T09:00:00",
        "fournisseur_nom": "Grossiste Central",
        "nb_lignes": 2,
        "nb_articles": 30,
    }
]

FOURNISSEURS = [
    {"id": 1, "nom": "Grossiste Central", "telephone": "", "email": "", "ifu_actif": True}
]

SUGGESTIONS = [
    {
        "medicament_id": 1,
        "code": "CIP-100",
        "nom": "Paracétamol 500",
        "stock": 4,
        "seuil_alerte": 10,
        "ventes_7j": 12,
        "besoin": 20,
        "a_commander": 16,
        "fournisseur_id": 1,
        "fournisseur_nom": "Grossiste Central",
    }
]

VENTES = [
    {
        "id": 7,
        "total_min": 4000,
        "mode_paiement": "especes",
        "statut": "validee",
        "cree_le": "2026-11-11T10:30:00",
        "vendeur": "dr.test",
        "client_nom": "",
        "facture_numero": "F-2026-000000007",
        "marge_min": 1000,
    }
]

COMPTES = [
    {
        "id": 1,
        "nom_utilisateur": "dr.test",
        "role": "pharmacien",
        "modules": ["stock", "ventes", "comptes"],
        "modules_explicites": False,
        "permissions": ["gerer_acces", "voir_prix_achat"],
        "permissions_explicites": False,
        "actif": True,
        "cree_le": "2026-11-01T08:00:00",
    }
]


class ApiFactice:
    """Assez de méthodes pour monter chaque écran, sans réseau."""

    def __init__(self, *, jeton: str | None, modules: list[str], permissions: list[str]) -> None:
        self.jeton = jeton
        self.modules = modules
        self.permissions = permissions
        self.nom_utilisateur = "dr.test"
        self.role = "pharmacien"
        self.commandes_creees: list[tuple[int, list[dict]]] = []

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

    async def lister_commandes(self) -> list[dict]:
        return list(COMMANDES)

    async def lister_fournisseurs(self) -> list[dict]:
        return list(FOURNISSEURS)

    async def suggestions_commande(self) -> list[dict]:
        return list(SUGGESTIONS)

    async def creer_commande(
        self, fournisseur_id: int, lignes: list[dict]
    ) -> dict:
        self.commandes_creees.append((fournisseur_id, lignes))
        return {**COMMANDES[0], "id": 13, "statut": "brouillon"}

    async def obtenir_commande(self, commande_id: int) -> dict:
        return {
            **COMMANDES[0],
            "fournisseur_id": 1,
            "lignes": [
                {"medicament_id": 1, "code": "CIP-100",
                 "nom": "Paracétamol 500", "quantite": 20},
                {"medicament_id": 2, "code": "CIP-200",
                 "nom": "Amoxicilline 500", "quantite": 10},
            ],
        }

    async def lister_ventes(self) -> list[dict]:
        return list(VENTES)

    async def obtenir_vente(self, vente_id: int) -> dict:
        return {
            **VENTES[0],
            "client_nom": "",
            "tva_min": 610,
            "avoir_numero": None,
            "lignes": [
                {"code": "CIP-100", "nom": "Paracétamol 500",
                 "quantite": 20, "prix_unitaire_min": 200},
            ],
        }

    async def lister_comptes(self) -> list[dict]:
        return list(COMPTES)

    async def changer_mon_mot_de_passe(
        self, _actuel: str, _nouveau: str
    ) -> dict:
        return {"etat": "ok"}

    def formater_prix(self, prix: int) -> str:
        return f"{prix} FCFA"


def _app(jeton: str | None = "jeton-test") -> PharmacieApp:
    app = PharmacieApp()
    app.api = ApiFactice(
        jeton=jeton,
        modules=[
            "stock", "caisse", "tableau", "produits", "journal", "chat",
            "commandes", "ventes", "comptes",
        ],
        permissions=[
            "entree_stock", "voir_prix_achat", "gerer_produits_controles",
            "creer_commande", "envoyer_commande", "recevoir_commande",
            "annuler_vente", "gerer_acces",
        ],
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
                (EcranCommandes(), EcranCommandes),
                (EcranVentes(), EcranVentes),
                (EcranComptes(), EcranComptes),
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


def test_caisse_garde_stock_et_prix_visibles_avec_un_nom_long() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(120, 40)) as pilote:
            await pilote.app.push_screen(EcranVente())
            await pilote.pause()
            ecran = pilote.app.screen
            tableau = ecran.query_one("#tableau", DataTable)
            # Code, Nom, Stock, Prix : largeurs fixes, nom tronqué.
            largeurs = [colonne.width for colonne in tableau.columns.values()]
            assert largeurs == [10, 30, 20, 14]
            assert sum(largeurs) <= 80

            cellule = str(tableau.get_cell_at(Coordinate(1, 1)))
            assert cellule.endswith("…")
            assert len(cellule) <= 30

            ecran._afficher_article("2")
            await pilote.pause()
            assert "boîte de 20" in ecran.query_one("#article").render().plain

    asyncio.run(scenario())


def test_caisse_adapte_les_colonnes_sur_terminal_etroit() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(100, 40)) as pilote:
            await pilote.app.push_screen(EcranVente())
            await pilote.pause()
            ecran = pilote.app.screen
            tableau = ecran.query_one("#tableau", DataTable)
            largeurs = [colonne.width for colonne in tableau.columns.values()]
            assert largeurs == [8, 16, 18, 12]
            # Stock et Prix restent visibles sans défilement horizontal.
            assert sum(largeurs) <= 60
            cellule = str(tableau.get_cell_at(Coordinate(1, 1)))
            assert cellule.endswith("…")

    asyncio.run(scenario())


def test_caisse_masque_le_code_sur_terminal_tres_etroit() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(88, 40)) as pilote:
            await pilote.app.push_screen(EcranVente())
            await pilote.pause()
            ecran = pilote.app.screen
            tableau = ecran.query_one("#tableau", DataTable)
            libelles = [str(colonne.label) for colonne in tableau.columns.values()]
            assert libelles == ["Nom", "Stock", "Prix"]
            largeurs = [colonne.width for colonne in tableau.columns.values()]
            assert largeurs == [16, 14, 11]
            assert len(tableau.columns) == 3

    asyncio.run(scenario())


def test_commandes_ventes_comptes_ont_leurs_raccourcis() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(110, 40)) as pilote:
            await pilote.app.push_screen(EcranAccueil("dr.test", "pharmacien"))
            await pilote.pause()
            accueil = pilote.app.screen
            assert accueil.query_one("#nav-commandes")
            assert accueil.query_one("#nav-ventes")
            assert accueil.query_one("#nav-comptes")
            assert accueil.query_one("#commandes")
            assert accueil.query_one("#ventes")
            assert accueil.query_one("#comptes")

            await pilote.press("8")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranCommandes)
            assert pilote.app.screen.query_one("#tableau").row_count == 1

            await pilote.press("escape")
            await pilote.pause()
            await pilote.press("9")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranVentes)
            assert pilote.app.screen.query_one("#tableau").row_count == 1

            await pilote.press("escape")
            await pilote.pause()
            await pilote.press("0")
            await pilote.pause()
            assert isinstance(pilote.app.screen, EcranComptes)
            assert pilote.app.screen.query_one("#tableau").row_count == 1

    asyncio.run(scenario())


def test_reception_commande_affiche_les_lignes() -> None:
    async def scenario() -> None:
        app = _app()
        commande = await app.api.obtenir_commande(12)
        async with app.run_test(size=(110, 40)) as pilote:
            await pilote.app.push_screen(EcranReceptionCommande(commande))
            await pilote.pause()
            ecran = pilote.app.screen
            assert isinstance(ecran, EcranReceptionCommande)
            assert ecran.query_one("#tableau").row_count == 2
            assert ecran.query_one("#lot")
            assert ecran.query_one("#peremption")

    asyncio.run(scenario())


def test_changer_son_mot_de_passe_ramene_a_la_connexion() -> None:
    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(100, 36)) as pilote:
            await pilote.app.push_screen(EcranAccueil("dr.test", "pharmacien"))
            await pilote.pause()
            await pilote.app.push_screen(EcranComptes())
            await pilote.pause()
            ecran = pilote.app.screen
            ecran._envoyer_mon_mot_de_passe("ancien", "nouveaupass123")
            await pilote.pause()
            assert pilote.app.api.jeton is None
            assert isinstance(pilote.app.screen, EcranConnexion)

    asyncio.run(scenario())


def test_comptes_sans_gerer_acces_montre_seulement_mon_mot_de_passe() -> None:
    from textual.css.query import NoMatches

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice(jeton="jeton", modules=["comptes"], permissions=[])
        async with app.run_test(size=(90, 32)) as pilote:
            await pilote.app.push_screen(EcranComptes())
            await pilote.pause()
            ecran = pilote.app.screen
            assert ecran.query_one("#m-actuel")
            with pytest.raises(NoMatches):
                ecran.query_one("#tableau")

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


def test_creer_brouillon_sans_fournisseur_affiche_un_avertissement() -> None:
    """Sélecteur vide = Select.NULL : « Créer le brouillon » ne doit pas planter."""

    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(110, 40)) as pilote:
            await pilote.app.push_screen(EcranCommandes())
            await pilote.pause()
            ecran = pilote.app.screen
            assert isinstance(ecran, EcranCommandes)
            assert ecran.query_one("#fournisseur", Select).value is Select.NULL

            await pilote.click("#nouvelle")
            await pilote.pause()

            assert isinstance(pilote.app.screen, EcranCommandes)
            messages = [notification.message for notification in app._notifications]
            assert any("Choisissez d'abord un fournisseur" in texte for texte in messages)

    asyncio.run(scenario())


def test_creer_brouillon_avec_fournisseur_appelle_le_serveur() -> None:
    """Fournisseur choisi : les suggestions partent en brouillon, sans erreur."""

    async def scenario() -> None:
        app = _app()
        async with app.run_test(size=(110, 40)) as pilote:
            await pilote.app.push_screen(EcranCommandes())
            await pilote.pause()
            await app.workers.wait_for_complete()
            ecran = pilote.app.screen
            assert isinstance(ecran, EcranCommandes)

            ecran.query_one("#fournisseur", Select).value = "1"
            await pilote.click("#nouvelle")
            await app.workers.wait_for_complete()
            await pilote.pause()

            assert app.api.commandes_creees == [
                (1, [{"medicament_id": 1, "quantite": 16}])
            ]

    asyncio.run(scenario())
