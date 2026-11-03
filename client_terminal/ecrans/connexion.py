"""Écran de connexion : nom d'utilisateur + mot de passe."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, Input, Static

from ..api_client import ErreurApi


class EcranConnexion(Screen):
    """Premier écran : identifiants, puis direction l'accueil."""

    BINDINGS = [("escape", "quitter", "Quitter")]

    def compose(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static("🏥 Pharmacie 360", id="titre")
            yield Static("Contact du serveur…", id="sous-titre")
            yield Input(placeholder="Nom d'utilisateur", id="nom")
            yield Input(placeholder="Mot de passe", password=True, id="mot_de_passe")
            yield Button("Se connecter", variant="primary", id="connexion")
            yield Static("", id="erreur")

    def on_mount(self) -> None:
        self._verifier_serveur()

    @work
    async def _verifier_serveur(self) -> None:
        """Vérifie au démarrage que le serveur répond (et récupère la monnaie)."""
        try:
            await self.app.api.sante()
        except ErreurApi as exc:
            self._maj("#sous-titre", f"❌ {exc}")
            return
        self._maj("#sous-titre", "Serveur joignable ✓")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "connexion":
            # Lecture des champs dans le fil de l'interface, puis appel réseau en tâche de fond.
            nom = self.query_one("#nom", Input).value.strip()
            mot_de_passe = self.query_one("#mot_de_passe", Input).value
            self._se_connecter(nom, mot_de_passe)

    @work
    async def _se_connecter(self, nom: str, mot_de_passe: str) -> None:
        try:
            donnees = await self.app.api.connexion(nom, mot_de_passe)
        except ErreurApi as exc:
            self._maj("#erreur", f"❌ {exc}")
            return
        self._accueil(donnees)

    def _accueil(self, donnees: dict) -> None:
        from .accueil import EcranAccueil
        self.app.push_screen(EcranAccueil(donnees["nom_utilisateur"], donnees["role"]))

    def _maj(self, identifiant: str, texte: str) -> None:
        # Si l'utilisateur a quitté l'écran pendant l'appel réseau, on ignore.
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_quitter(self) -> None:
        self.app.exit()
