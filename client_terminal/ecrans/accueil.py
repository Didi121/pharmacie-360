"""Écran d'accueil : menu cliquable et raccourcis clavier."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Button, Static

from ..navigation import entrees_visibles, ouvrir
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app


class EcranAccueil(EcranAvecChrome):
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
        ("8", "aller_commandes", "Commandes"),
        ("9", "aller_ventes", "Ventes"),
        ("0", "aller_comptes", "Comptes"),
        ("f2", "aller_caisse", "Caisse"),
        ("f3", "aller_stock", "Stock"),
        ("f4", "aller_produits", "Produits"),
        ("ctrl+q", "deconnexion", "Quitter"),
    ]

    def __init__(self, nom_utilisateur: str, role: str) -> None:
        super().__init__(classes="module-accueil")
        self.nom_utilisateur = nom_utilisateur
        self.role = role

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "pharmacie", "Pharmacie 360"), id="titre")
            yield Static(
                f"Connecté : {self.nom_utilisateur} ({self.role})", id="sous-titre"
            )
            yield Static(
                "Souris ou clavier : 1 Stock · 2/F2 Caisse · 3 Alertes · "
                "4/F4 Produits · 5 Journal · 6 Registre · 7 Assistant · "
                "8 Commandes · 9 Ventes · 0 Comptes · Ctrl+P palette · Esc sortie",
                id="aide-raccourcis",
            )
            for entree in entrees_visibles(self.app.api):
                yield Button(
                    f"{entree.chiffre}  {etiquette_app(self.app, entree.icone, entree.detail)}",
                    variant=entree.variante,
                    id=entree.identifiant,
                )
            yield Button(
                etiquette_app(self.app, "deconnexion", "Déconnexion (Esc)"),
                id="deconnexion",
            )

    def on_mount(self) -> None:
        self.app.sub_title = f"{self.nom_utilisateur} · {self.role}"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self._ouvrir(event.button.id or "")

    def _ouvrir(self, identifiant: str) -> None:
        # La déconnexion de cet écran reste locale (un seul retour arrière) :
        # c'est le comportement du raccourci Échap / du bouton de l'accueil.
        if identifiant == "deconnexion":
            self._deconnecter()
            return
        ouvrir(self.app, identifiant)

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

    def action_aller_commandes(self) -> None:
        self._ouvrir("commandes")

    def action_aller_ventes(self) -> None:
        self._ouvrir("ventes")

    def action_aller_comptes(self) -> None:
        self._ouvrir("comptes")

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
