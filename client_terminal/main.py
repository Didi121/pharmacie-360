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
/* Thème monochrome, inspiré de aion.bio : noir sur blanc, angles droits. */
Screen {
    align: center middle;
    background: #ffffff;
    color: #000000;
}
#conteneur {
    width: 92%;
    max-width: 96;
    height: auto;
    padding: 1 2;
    border: solid #000000;
}
#titre {
    text-align: center;
    text-style: bold;
    color: #000000;
    margin-bottom: 1;
}
#sous-titre {
    text-align: center;
    color: #666666;
    margin-bottom: 1;
}
#erreur {
    color: #000000;
    text-style: bold;
    height: 1;
    margin-top: 1;
}
#etat {
    color: #666666;
    margin-top: 1;
}
#aide-lots {
    color: #666666;
    margin-top: 0;
}
#aide-raccourcis {
    text-align: center;
    color: #666666;
    margin-bottom: 1;
}
#panier {
    height: auto;
    min-height: 1;
    margin-top: 1;
    border-top: solid #000000;
    padding-top: 1;
}
#total {
    text-style: bold;
    color: #000000;
    margin-top: 1;
}
#reponse {
    height: auto;
    min-height: 3;
    margin-top: 1;
    padding: 1;
    border: solid #000000;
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
#tva-mode {
    width: 2fr;
}
#tva-taux {
    width: 24;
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
