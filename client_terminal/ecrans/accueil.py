"""Écran d'accueil : menu cliquable et raccourcis clavier."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Static


class EcranAccueil(Screen):
    """Le menu : stock, caisse, alertes, assistant, déconnexion.

    Cliquable à la souris ET raccourcis clavier (chiffres / F2–F4).
    """

    BINDINGS = [
        ("escape", "deconnexion", "Déconnexion"),
        ("1", "aller_stock", "Stock"),
        ("2", "aller_caisse", "Caisse"),
        ("3", "aller_alertes", "Alertes"),
        ("4", "aller_produits", "Produits"),
        ("5", "aller_journal", "Journal"),
        ("6", "aller_registre", "Registre"),
        ("7", "aller_assistant", "Assistant"),
        ("f2", "aller_caisse", "Caisse"),
        ("f3", "aller_stock", "Stock"),
        ("f4", "aller_produits", "Produits"),
        ("ctrl+q", "deconnexion", "Quitter"),
    ]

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
            yield Static(
                "Souris ou clavier : 1 Stock · 2/F2 Caisse · 3 Alertes · "
                "4/F4 Produits · Esc sortie",
                id="aide-raccourcis",
            )
            if "stock" in modules:
                yield Button("1  📦 Stock", variant="primary", id="stock")
            if "caisse" in modules:
                yield Button("2  🛒 Caisse — nouvelle vente", variant="success", id="vente")
            if "stock" in modules and self.role != "caissier":
                yield Button("3  🔔 Alertes de stock", variant="warning", id="alertes")
            if "produits" in modules and self.role == "pharmacien":
                yield Button("4  📝 Produits (ajouter / modifier / supprimer)", id="produits")
            if "journal" in modules:
                yield Button("5  🕵️ Journal d'audit", id="journal")
            if "gerer_produits_controles" in (self.app.api.permissions or []):
                yield Button("6  📒 Registre des stupéfiants", id="registre")
            if "chat" in modules and self.role != "caissier":
                yield Button("7  🤖 Assistant IA", id="assistant")
            yield Button("🚪 Déconnexion (Esc)", id="deconnexion")

    def on_mount(self) -> None:
        self.app.sub_title = f"{self.nom_utilisateur} · {self.role}"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self._ouvrir(event.button.id or "")

    def _ouvrir(self, identifiant: str) -> None:
        modules = self.app.api.modules or []
        if identifiant == "stock" and "stock" in modules:
            from .stock import EcranStock
            self.app.push_screen(EcranStock())
        elif identifiant == "vente" and "caisse" in modules:
            from .vente import EcranVente
            self.app.push_screen(EcranVente())
        elif identifiant == "alertes" and "stock" in modules and self.role != "caissier":
            from .stock import EcranStock
            self.app.push_screen(EcranStock(en_alerte=True))
        elif identifiant == "assistant" and "chat" in modules and self.role != "caissier":
            from .assistant import EcranAssistant
            self.app.push_screen(EcranAssistant())
        elif identifiant == "produits" and "produits" in modules and self.role == "pharmacien":
            from .produits import EcranProduits
            self.app.push_screen(EcranProduits())
        elif identifiant == "journal" and "journal" in modules:
            from .journal import EcranJournal
            self.app.push_screen(EcranJournal())
        elif identifiant == "registre" and "gerer_produits_controles" in (
            self.app.api.permissions or []
        ):
            from .registre import EcranRegistre
            self.app.push_screen(EcranRegistre())
        elif identifiant == "deconnexion":
            self._deconnecter()

    def action_aller_stock(self) -> None:
        self._ouvrir("stock")

    def action_aller_caisse(self) -> None:
        self._ouvrir("vente")

    def action_aller_alertes(self) -> None:
        self._ouvrir("alertes")

    def action_aller_produits(self) -> None:
        self._ouvrir("produits")

    def action_aller_journal(self) -> None:
        self._ouvrir("journal")

    def action_aller_registre(self) -> None:
        self._ouvrir("registre")

    def action_aller_assistant(self) -> None:
        self._ouvrir("assistant")

    @work
    async def _deconnecter(self) -> None:
        try:
            await self.app.api.deconnexion()
        except Exception:
            self.app.api.jeton = None
        self.app.sub_title = "Gestion de pharmacie — terminal"
        self.app.pop_screen()

    def action_deconnexion(self) -> None:
        self._deconnecter()
