"""Écran d'accueil : le menu principal, entièrement cliquable."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Static


class EcranAccueil(Screen):
    """Le menu : stock, caisse, alertes, assistant, déconnexion."""

    BINDINGS = [("escape", "deconnexion", "Déconnexion")]

    def __init__(self, nom_utilisateur: str, role: str) -> None:
        super().__init__()
        self.nom_utilisateur = nom_utilisateur
        self.role = role

    def compose(self) -> ComposeResult:
        modules = self.app.api.modules or []
        with Vertical(id="conteneur"):
            yield Static("🏥 Pharmacie 360", id="titre")
            yield Static(
                f"Connecté : {self.nom_utilisateur} ({self.role})", id="sous-titre"
            )
            if "stock" in modules:
                yield Button("📦 Stock", variant="primary", id="stock")
            if "caisse" in modules:
                yield Button("🛒 Caisse — nouvelle vente", variant="success", id="vente")
            if "stock" in modules and self.role != "caissier":
                yield Button("🔔 Alertes de stock", variant="warning", id="alertes")
            if "chat" in modules and self.role != "caissier":
                yield Button("🤖 Assistant IA", id="assistant")
            if "produits" in modules and self.role == "pharmacien":
                yield Button("📝 Produits (ajouter / modifier / supprimer)", id="produits")
            if "journal" in modules:
                yield Button("🕵️ Journal d'audit", id="journal")
            if "gerer_produits_controles" in (self.app.api.permissions or []):
                yield Button("📒 Registre des stupéfiants", id="registre")
            yield Button("🚪 Déconnexion", id="deconnexion")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "stock":
            from .stock import EcranStock
            self.app.push_screen(EcranStock())
        elif identifiant == "vente":
            from .vente import EcranVente
            self.app.push_screen(EcranVente())
        elif identifiant == "alertes":
            from .stock import EcranStock
            self.app.push_screen(EcranStock(en_alerte=True))
        elif identifiant == "assistant":
            from .assistant import EcranAssistant
            self.app.push_screen(EcranAssistant())
        elif identifiant == "produits":
            from .produits import EcranProduits
            self.app.push_screen(EcranProduits())
        elif identifiant == "journal":
            from .journal import EcranJournal
            self.app.push_screen(EcranJournal())
        elif identifiant == "registre":
            from .registre import EcranRegistre
            self.app.push_screen(EcranRegistre())
        elif identifiant == "deconnexion":
            self._deconnecter()

    def _deconnecter(self) -> None:
        self.app.api.jeton = None
        self.app.pop_screen()

    def action_deconnexion(self) -> None:
        self._deconnecter()
