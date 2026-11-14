"""Boîte de confirmation pour les actions destructrices du terminal.

Une suppression ou une annulation ne doit jamais partir sur un simple clic
mal placé : cet écran modal exige un « Oui » explicite (ou Échap).
"""
from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from .icones import etiquette_app


class Confirmation(ModalScreen[bool]):
    """Demande « Oui / Non » et renvoie le choix au code appelant."""

    BINDINGS = [("escape", "annuler", "Annuler")]

    def __init__(self, message: str, titre: str = "Confirmation") -> None:
        super().__init__(classes="module-confirmation")
        self.message = message
        self.titre = titre

    def compose(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "alerte", self.titre), id="titre")
            yield Static(self.message, id="sous-titre")
            with Horizontal():
                yield Button(
                    etiquette_app(self.app, "valider", "Oui, confirmer"),
                    variant="warning",
                    id="confirmer",
                )
                yield Button(
                    etiquette_app(self.app, "annuler", "Non, revenir"),
                    id="annuler",
                )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirmer":
            self.dismiss(True)
        elif event.button.id == "annuler":
            self.dismiss(False)

    def action_annuler(self) -> None:
        self.dismiss(False)
