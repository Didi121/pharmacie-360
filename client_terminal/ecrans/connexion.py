"""Écran de connexion : nom d'utilisateur + mot de passe."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, Input, Static

from ..api_client import ErreurApi
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app, suffixe_app


class EcranConnexion(EcranAvecChrome):
    """Premier écran : identifiants, puis direction l'accueil."""

    BINDINGS = [("escape", "quitter", "Quitter")]

    def __init__(self) -> None:
        super().__init__(classes="module-connexion")

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "pharmacie", "Pharmacie 360"), id="titre")
            yield Static("Contact du serveur…", id="sous-titre")
            yield Input(placeholder="Nom d'utilisateur", id="nom")
            yield Input(placeholder="Mot de passe", password=True, id="mot_de_passe")
            yield Button(
                etiquette_app(self.app, "connexion", "Se connecter"),
                variant="primary",
                id="connexion",
            )
            yield Static("", id="erreur")

    def on_mount(self) -> None:
        self._verifier_serveur()

    @work
    async def _verifier_serveur(self) -> None:
        """Vérifie au démarrage que le serveur répond (et récupère la monnaie)."""
        try:
            await self.app.api.sante()
        except ErreurApi as exc:
            self.app.serveur_joignable = False
            self._maj("#sous-titre", etiquette_app(self.app, "erreur", str(exc)))
            return
        self.app.serveur_joignable = True
        self._maj("#sous-titre", suffixe_app(self.app, "ok", "Serveur joignable"))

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
            self._maj("#erreur", etiquette_app(self.app, "erreur", str(exc)))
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
