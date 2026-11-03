"""L'application terminal de la Pharmacie 360 (Textual).

Lancement (depuis la racine du projet) :
    python -m client_terminal

L'application ne touche jamais la base directement : elle parle au serveur
par HTTP (voir api_client.py). Cliquable à la souris ET pilotable au clavier.
"""
from __future__ import annotations

from textual.app import App, ComposeResult
from textual.widgets import Footer, Header

from .api_client import ClientApi
from .ecrans.connexion import EcranConnexion

CSS = """
Screen {
    align: center middle;
}
#conteneur {
    width: 92%;
    max-width: 96;
    height: auto;
    padding: 1 2;
    border: round $primary;
}
#titre {
    text-align: center;
    text-style: bold;
    color: $primary;
    margin-bottom: 1;
}
#sous-titre {
    text-align: center;
    color: $text-muted;
    margin-bottom: 1;
}
#erreur {
    color: $error;
    height: 1;
    margin-top: 1;
}
#etat {
    color: $text-muted;
    margin-top: 1;
}
#panier {
    height: auto;
    min-height: 1;
    margin-top: 1;
    border-top: solid $primary-darken-3;
    padding-top: 1;
}
#total {
    text-style: bold;
    color: $success;
    margin-top: 1;
}
#reponse {
    height: auto;
    min-height: 3;
    margin-top: 1;
    padding: 1;
    border: round $primary-darken-3;
}
Button {
    margin-top: 1;
}
Input {
    margin-top: 1;
}
DataTable {
    height: 1fr;
    margin-top: 1;
}
/* Dans les rangées horizontales, les champs partagent l'espace avec les boutons
   (sinon un champ de 100 % pousse le bouton hors de l'écran). */
Horizontal Input {
    width: 1fr;
}
#quantite {
    width: 6;
}
"""


class PharmacieApp(App):
    """L'application : un seul client API, des écrans empilés."""

    TITLE = "Pharmacie 360"
    SUB_TITLE = "Gestion de pharmacie — terminal"
    CSS = CSS

    def __init__(self) -> None:
        super().__init__()
        self.api = ClientApi()

    def compose(self) -> ComposeResult:
        yield Header()
        yield Footer()

    def on_mount(self) -> None:
        self.push_screen(EcranConnexion())
