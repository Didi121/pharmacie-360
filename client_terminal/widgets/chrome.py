"""Barre latérale et barre d'état, visibles au-dessus des écrans.

La barre latérale ne s'affiche qu'avec un jeton : l'écran de connexion reste
plein cadre. Les entrées suivent les modules du compte (voir navigation.py).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, Static

from ..navigation import entrees_visibles, identifiant_courant, ouvrir
from .icones import etiquette_app

_FUSEAU = ZoneInfo("Africa/Porto-Novo")


def _heure() -> str:
    try:
        return datetime.now(_FUSEAU).strftime("%H:%M")
    except Exception:
        return datetime.now().strftime("%H:%M")


class BarreLaterale(Vertical):
    """Les modules du compte, plus la sortie. Les identifiants sont préfixés ``nav-``
    pour ne pas entrer en collision avec les boutons de l'écran d'accueil."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.display = False
        self._signature: tuple | None = None

    def compose(self) -> ComposeResult:
        yield Static(etiquette_app(self.app, "pharmacie", "Pharmacie 360"), id="marque")
        yield Static("1–7    ·    Ctrl+P", id="marque-sous")
        yield Vertical(id="nav-modules")
        yield Button(
            etiquette_app(self.app, "deconnexion", "Déconnexion"),
            id="nav-deconnexion",
        )

    def on_mount(self) -> None:
        self.app.screen_change_signal.subscribe(self, self._sur_ecran)
        self._sur_ecran(self.app.screen)

    def _sur_ecran(self, _ecran: object) -> None:
        # Groupe dédié : exclusive ne doit pas annuler les chargements d'écrans.
        self.run_worker(
            self._appliquer(),
            group="barre-laterale",
            exclusive=True,
            exit_on_error=False,
        )

    async def _appliquer(self) -> None:
        api = self.app.api
        connecte = bool(getattr(api, "jeton", None))
        self.display = connecte
        try:
            conteneur = self.query_one("#nav-modules", Vertical)
        except NoMatches:
            return
        if not connecte:
            self._signature = None
            await conteneur.remove_children()
            return
        visibles = entrees_visibles(api)
        actif = identifiant_courant(self.app.screen)
        signature = (tuple(entree.identifiant for entree in visibles), actif)
        if signature == self._signature:
            return
        await conteneur.remove_children()
        boutons: list[Button] = []
        for entree in visibles:
            bouton = Button(
                f"{entree.chiffre}  {etiquette_app(self.app, entree.icone, entree.titre)}",
                id=f"nav-{entree.identifiant}",
            )
            if entree.identifiant == actif:
                bouton.add_class("nav-actif")
            boutons.append(bouton)
        if boutons:
            await conteneur.mount(*boutons)
        # Posé après le montage : un rafraîchissement annulé entre-temps recommencera.
        self._signature = signature

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id or ""
        if not identifiant.startswith("nav-"):
            return
        event.stop()
        ouvrir(self.app, identifiant.removeprefix("nav-"))


class BarreEtat(Static):
    """Utilisateur, rôle, serveur, heure (Porto-Novo) et le rappel Ctrl+P."""

    def on_mount(self) -> None:
        self.app.screen_change_signal.subscribe(self, lambda _ecran: self.mettre_a_jour())
        self.set_interval(1, self.mettre_a_jour)
        self.mettre_a_jour()

    def mettre_a_jour(self) -> None:
        api = self.app.api
        nom = str(getattr(api, "nom_utilisateur", "") or "")
        role = str(getattr(api, "role", "") or "")
        jeton = getattr(api, "jeton", None)
        if jeton or nom:
            qui = etiquette_app(self.app, "utilisateur", nom or "connecté")
        else:
            qui = etiquette_app(self.app, "utilisateur", "hors session")
            role = ""
        etat = getattr(self.app, "serveur_joignable", None)
        if etat is True:
            serveur = etiquette_app(self.app, "serveur_ok", "serveur joignable")
            style_serveur = "#3dffb0"
        elif etat is False:
            serveur = etiquette_app(self.app, "serveur_ko", "serveur coupé")
            style_serveur = "#ff5d73"
        else:
            serveur = etiquette_app(self.app, "serveur_ko", "serveur …")
            style_serveur = "#8b9aa3"
        heure = etiquette_app(self.app, "horloge", _heure())
        texte = Text()
        texte.append(qui, style="bold #e7eef2")
        if role:
            texte.append(f"  {role}", style="#8b9aa3")
        texte.append("   ")
        texte.append(serveur, style=style_serveur)
        texte.append("   ")
        texte.append(heure, style="#8b9aa3")
        texte.append("   ")
        texte.append(etiquette_app(self.app, "commande", "Ctrl+P"), style="bold #3df0ff")
        self.update(texte)


class EcranAvecChrome(Screen):
    """Écran métier avec sa barre latérale et sa barre d'état.

    Elles vivent dans l'écran (et non sur l'application) pour apparaître dans
    ``save_screenshot``, qui ne dessine que l'écran courant.
    """

    def compose(self) -> ComposeResult:
        # Disposition en colonnes : ``save_screenshot`` ne dessine que l'écran,
        # et un dock sur l'application n'y figure pas. La barre d'état reste
        # sous le contenu, la barre latérale à gauche, sans se chevaucher.
        with Horizontal(id="chassis"):
            yield BarreLaterale(id="barre-laterale")
            with Vertical(id="colonne"):
                yield from self.composer()
                yield BarreEtat(id="barre-etat")

    def composer(self) -> ComposeResult:
        yield from ()
