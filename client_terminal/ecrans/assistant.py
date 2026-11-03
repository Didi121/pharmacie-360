"""Écran assistant : poser une question au modèle IA (phase 5).

Le serveur n'envoie au modèle que la question + une liste blanche de contexte
(voir serveur/services/assistant.py) : jamais de prix ni de données personnelles.
"""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, Input, Static

from ..api_client import ErreurApi


class EcranAssistant(Screen):
    """Un champ de question, un bouton, la réponse en dessous."""

    BINDINGS = [("escape", "retour", "Retour")]

    def compose(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static("🤖 Assistant IA", id="titre")
            yield Static(
                "Posez une question sur le stock (le modèle ne reçoit ni prix ni données personnelles).",
                id="sous-titre",
            )
            with Horizontal():
                yield Input(placeholder="Votre question…", id="question")
                yield Button("Envoyer", variant="primary", id="envoyer")
            yield Static("", id="reponse")
            yield Button("Retour", id="retour")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "envoyer":
            question = self.query_one("#question", Input).value.strip()
            if not question:
                self.notify("Posez d'abord une question.", severity="warning")
                return
            self._envoyer(question)
        elif event.button.id == "retour":
            self.app.pop_screen()

    @work
    async def _envoyer(self, question: str) -> None:
        self._maj("#reponse", "Réflexion…")
        try:
            donnees = await self.app.api.questionner_assistant(question)
        except ErreurApi as exc:
            self._maj("#reponse", f"❌ {exc}")
            return
        self._maj("#reponse", donnees.get("reponse", ""))

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass  # écran quitté pendant l'appel réseau

    def action_retour(self) -> None:
        self.app.pop_screen()
