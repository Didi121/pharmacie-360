"""Écran registre : consultation en lecture seule du registre des stupéfiants.

Réservé aux comptes habilités (permission « gerer_produits_controles ») : le
menu ne le propose qu'à eux, et le serveur refuse (403) pour les autres.
Aucune action d'écriture ici : la table est append-only.
"""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Static

from ..api_client import ErreurApi
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app

PAR_PAGE = 100


class EcranRegistre(EcranAvecChrome):
    """Le registre officiel : dispensations et retours, la plus récente en premier."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-registre")
        self.lignes: list[dict] = []
        self.termine = False  # vrai quand la dernière page est affichée
        self.generation = 0   # change à chaque réinitialisation (résultats périmés ignorés)

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(
                etiquette_app(self.app, "registre", "Registre officiel des stupéfiants"),
                id="titre",
            )
            yield Static(
                "Lecture seule — chaque ligne est écrite à la vente et ne peut "
                "être ni modifiée ni effacée.",
                id="sous-titre",
            )
            yield DataTable(id="tableau")
            yield Static("", id="etat")
            with Horizontal():
                yield Button(etiquette_app(self.app, "voir_plus", "Voir plus"), id="voir-plus")
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("N°", "Date", "Spécialité", "Liste", "Qté", "Lot", "Patient", "Prescripteur", "Auteur")
        tableau.cursor_type = "row"
        self.charger()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "voir-plus":
            self.charger_suite()
        elif event.button.id == "retour":
            self.app.pop_screen()

    @work(exclusive=True)
    async def charger(self) -> None:
        """Recharge la première page (rafraîchissement à l'ouverture)."""
        self.generation += 1
        self.lignes = []
        self.termine = False
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant un appel réseau
        tableau.clear()
        await self._charger_page(0, self.generation)

    @work(exclusive=True)
    async def charger_suite(self) -> None:
        """Ajoute la page suivante à celles déjà affichées (« voir plus »)."""
        if self.termine:
            return
        await self._charger_page(len(self.lignes), self.generation)

    async def _charger_page(self, decalage: int, generation: int) -> None:
        try:
            page = await self.app.api.registre_controles(
                limite=PAR_PAGE, decalage=decalage
            )
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        # Une réinitialisation est passée pendant l'appel réseau : ce résultat
        # appartient à l'ancien écran, on le jette.
        if generation != self.generation:
            return
        if decalage == 0:
            self.lignes = page
        else:
            self.lignes.extend(page)
        self.termine = len(page) < PAR_PAGE
        self._remplir(page)

    def _remplir(self, page: list[dict]) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        for ligne in page:
            retour = " ← retour" if ligne["retour_de_id"] else ""
            tableau.add_row(
                str(ligne["numero_registre"]),
                ligne["date_dispensation"].replace("T", " ")[:16],
                ligne["specialite"] + retour,
                ligne["liste"],
                str(ligne["quantite"]),
                ligne["numero_lot"],
                ligne["patient"],
                ligne["prescripteur_nom"],
                ligne["auteur_nom"],
                key=str(ligne["id"]),
            )
        try:
            bouton = self.query_one("#voir-plus", Button)
        except NoMatches:
            return
        bouton.disabled = self.termine
        suite = "" if self.termine else " — « Voir plus » pour remonter plus loin"
        if self.lignes:
            self._maj("#etat", f"{len(self.lignes)} ligne(s) affichée(s){suite}")
        else:
            self._maj("#etat", "Le registre est vide.")

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
