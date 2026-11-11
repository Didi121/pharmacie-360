"""L'application terminal de la Pharmacie 360 (Textual).

Lancement (depuis la racine du projet) :
    python -m client_terminal

L'application ne touche jamais la base directement : elle parle au serveur
par HTTP (voir api_client.py). Cliquable à la souris ET pilotable au clavier.

Icônes : variable d'environnement PHARMA_ICONES=auto|nerd|unicode|aucune
(voir widgets/icones.py). Le thème sombre « sambo » est le rendu par défaut.
"""
from __future__ import annotations

from textual.app import App, ComposeResult
from textual.theme import Theme

from .api_client import ClientApi
from .ecrans.connexion import EcranConnexion
from .widgets.icones import JeuIcones
from .widgets.palette import FournisseurModules

# Noir profond, cyan électrique : le rendu demandé pour le comptoir.
THEME_SAMBO = Theme(
    name="sambo",
    primary="#3df0ff",
    secondary="#7aa2ff",
    accent="#3df0ff",
    warning="#ffb020",
    error="#ff5d73",
    success="#3dffb0",
    foreground="#e7eef2",
    background="#050608",
    surface="#0c1014",
    panel="#10161c",
    boost="#16303a",
    dark=True,
    variables={
        "text-muted": "#8b9aa3",
        "border": "#1c4550",
        "border-blurred": "#143038",
        "footer-background": "#10161c",
        "footer-key-foreground": "#3df0ff",
        "block-cursor-background": "#3df0ff",
        "block-cursor-foreground": "#050608",
        "block-cursor-text-style": "none",
        "input-selection-background": "#3df0ff 35%",
        "input-cursor-background": "#3df0ff",
        "input-cursor-foreground": "#050608",
        "button-color-foreground": "#e7eef2",
    },
)


class PharmacieApp(App):
    """L'application : un seul client API, des écrans empilés, un chrome fixe."""

    TITLE = "Pharmacie 360"
    SUB_TITLE = "Gestion de pharmacie — terminal"
    CSS_PATH = "theme.tcss"
    COMMANDS = App.COMMANDS | {FournisseurModules}

    def __init__(self) -> None:
        super().__init__()
        self.register_theme(THEME_SAMBO)
        self.api = ClientApi()
        self.icones = JeuIcones.depuis_environnement()
        # None tant que /api/sante n'a pas répondu ; la barre d'état l'affiche.
        self.serveur_joignable: bool | None = None

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return {"text-muted": "#8b9aa3"}

    def compose(self) -> ComposeResult:
        # Le chrome (barre latérale, barre d'état) est porté par chaque écran.
        yield from ()

    def on_mount(self) -> None:
        self.theme = "sambo"
        self.set_interval(30, self._planifier_sondage)
        self._planifier_sondage()
        self.push_screen(EcranConnexion())

    def _planifier_sondage(self) -> None:
        self.run_worker(
            self._sonder_serveur(),
            group="sante",
            exclusive=True,
            exit_on_error=False,
        )

    async def _sonder_serveur(self) -> None:
        """Un seul sondage pour toute l'application : la barre d'état lit le drapeau."""
        try:
            await self.api.sante()
        except Exception:
            self.serveur_joignable = False
        else:
            self.serveur_joignable = True
