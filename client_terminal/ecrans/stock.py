"""Écran stock : tableau des médicaments, recherche instantanée, alertes."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static

from ..api_client import ErreurApi


class EcranStock(Screen):
    """Liste les médicaments ; mode « alertes » si en_alerte=True."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self, en_alerte: bool = False) -> None:
        super().__init__()
        self.en_alerte = en_alerte
        self.medicaments: list[dict] = []

    def compose(self) -> ComposeResult:
        titre = "🔔 Alertes de stock" if self.en_alerte else "📦 Stock"
        with Vertical(id="conteneur"):
            yield Static(titre, id="titre")
            with Horizontal():
                yield Input(placeholder="Rechercher (nom, code…)", id="recherche")
                yield Button("↻ Rafraîchir", id="rafraichir")
            yield DataTable(id="tableau")
            yield Static("", id="etat")
            yield Button("Retour", id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("Code", "Nom", "Forme", "Stock", "Prix", "Seuil")
        tableau.cursor_type = "row"
        self.charger("")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "recherche":
            self.charger(event.input.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "rafraichir":
            self.charger(self.query_one("#recherche", Input).value)
        elif event.button.id == "retour":
            self.app.pop_screen()

    @work(exclusive=True)
    async def charger(self, recherche: str) -> None:
        """Charge la liste. exclusive=True : une nouvelle recherche annule la précédente."""
        try:
            if self.en_alerte:
                self.medicaments = await self.app.api.alertes()
            else:
                self.medicaments = await self.app.api.lister_medicaments(recherche)
        except ErreurApi as exc:
            self._maj("#etat", f"❌ {exc}")
            return
        self._remplir()

    def _remplir(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for medicament in self.medicaments:
            stock_valeur = medicament["stock"]
            alerte = " ⚠" if stock_valeur <= medicament["seuil_alerte"] else ""
            tableau.add_row(
                medicament["code"],
                medicament["nom"],
                medicament["forme"],
                str(stock_valeur) + alerte,
                self.app.api.formater_prix(medicament["prix_vente_min"]),
                str(medicament["seuil_alerte"]),
                key=str(medicament["id"]),
            )
        self._maj("#etat", f"{len(self.medicaments)} médicament(s) affiché(s)")

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
