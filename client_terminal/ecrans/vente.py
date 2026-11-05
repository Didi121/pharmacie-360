"""Écran caisse : choisir des articles, composer un panier, encaisser."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static

from ..api_client import ErreurApi


class EcranVente(Screen):
    """Caisse : sélection → panier → encaissement (tout à la souris ou au clavier)."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__()
        self.medicaments: list[dict] = []
        # medicament_id -> {"med": dict, "quantite": int}
        self.panier: dict[int, dict] = {}
        self.selection: str | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static("🛒 Caisse", id="titre")
            yield Static(
                f"Opérateur : {self.app.api.nom_utilisateur or '—'} "
                f"({self.app.api.role or '—'})", id="sous-titre"
            )
            with Horizontal():
                yield Input(placeholder="Rechercher", id="recherche")
                yield Input(value="1", placeholder="Qté", id="quantite", restrict="[0-9]*")
                yield Button("➕ Ajouter", variant="success", id="ajouter")
            yield DataTable(id="tableau")
            yield Static("Panier vide.", id="panier")
            yield Static("Total : 0", id="total")
            with Horizontal():
                yield Button("💵 Encaisser", variant="primary", id="encaisser")
                yield Button("🗑 Vider", id="vider")
                yield Button("Retour", id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("Code", "Nom", "Stock", "Prix")
        tableau.cursor_type = "row"
        self.charger("")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "recherche":
            self.charger(event.input.value)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "ajouter":
            self.ajouter_au_panier()
        elif identifiant == "vider":
            self.panier.clear()
            self._rafraichir_panier()
        elif identifiant == "encaisser":
            self._encaisser()
        elif identifiant == "retour":
            self.app.pop_screen()

    # --- Panier ------------------------------------------------------------

    def ajouter_au_panier(self) -> None:
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une ligne du tableau.", severity="warning")
            return
        medicament = next(
            (m for m in self.medicaments if str(m["id"]) == self.selection), None
        )
        if medicament is None:
            return
        try:
            quantite = int(self.query_one("#quantite", Input).value.strip())
        except ValueError:
            self.app.notify("Quantité invalide.", severity="error")
            return
        if quantite <= 0:
            self.app.notify("Quantité invalide.", severity="error")
            return
        if medicament["id"] not in self.panier:
            self.panier[medicament["id"]] = {"med": medicament, "quantite": 0}
        self.panier[medicament["id"]]["quantite"] += quantite
        self._rafraichir_panier()

    def _rafraichir_panier(self) -> None:
        try:
            panier = self.query_one("#panier", Static)
            total = self.query_one("#total", Static)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        if not self.panier:
            panier.update("Panier vide.")
            total.update("Total : 0")
            return
        lignes = []
        for element in self.panier.values():
            medicament = element["med"]
            montant = medicament["prix_vente_min"] * element["quantite"]
            lignes.append(
                f"- {medicament['nom']} × {element['quantite']} — "
                f"{self.app.api.formater_prix(montant)}"
            )
        total_panier = sum(
            e["med"]["prix_vente_min"] * e["quantite"] for e in self.panier.values()
        )
        panier.update("\n".join(lignes))
        total.update(f"Total : {self.app.api.formater_prix(total_panier)}")

    # --- Encaissement ------------------------------------------------------

    def _encaisser(self) -> None:
        if not self.panier:
            self.app.notify("Le panier est vide.", severity="warning")
            return
        lignes = [
            {"medicament_id": identifiant, "quantite": element["quantite"]}
            for identifiant, element in self.panier.items()
        ]
        self._envoyer_vente(lignes)

    @work
    async def _envoyer_vente(self, lignes: list[dict]) -> None:
        try:
            vente = await self.app.api.enregistrer_vente(lignes)
        except ErreurApi as exc:
            self._notifier_erreur(str(exc))
            return
        self._vente_reussie(vente)

    def _vente_reussie(self, vente: dict) -> None:
        total = self.app.api.formater_prix(vente["total_min"])
        message = f"Vente enregistrée : {total} ✓"
        if vente.get("facture_numero"):
            message += f" — Facture interne {vente['facture_numero']}"
        self.app.notify(message, severity="information")
        self.panier.clear()
        self._rafraichir_panier()
        try:
            recherche = self.query_one("#recherche", Input).value
        except NoMatches:
            return
        self.charger(recherche)

    def _notifier_erreur(self, message: str) -> None:
        self.app.notify(f"❌ {message}", severity="error")

    # --- Chargement --------------------------------------------------------

    @work(exclusive=True)
    async def charger(self, recherche: str) -> None:
        try:
            self.medicaments = await self.app.api.lister_medicaments(recherche)
        except ErreurApi as exc:
            self._notifier_erreur(str(exc))
            return
        self._remplir_tableau()

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for medicament in self.medicaments:
            tableau.add_row(
                medicament["code"],
                medicament["nom"],
                str(medicament["stock"]),
                self.app.api.formater_prix(medicament["prix_vente_min"]),
                key=str(medicament["id"]),
            )

    def action_retour(self) -> None:
        self.app.pop_screen()
