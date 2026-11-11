"""Palette Ctrl+P : les modules autorisés, le retour, la déconnexion.

Les commandes système de Textual (thème, quitter) restent disponibles :
elles sont déclarées sur l'application, à côté de ce fournisseur.
"""
from __future__ import annotations

from textual.command import DiscoveryHit, Hit, Hits, Provider

from ..navigation import entrees_visibles, lancer_deconnexion, ouvrir
from .icones import etiquette_app


class FournisseurModules(Provider):
    """Les actions des modules cochés pour le compte connecté."""

    def _actions(self) -> list[tuple[str, object, str]]:
        app = self.app
        actions: list[tuple[str, object, str]] = []
        for entree in entrees_visibles(app.api):
            nom = etiquette_app(
                app, entree.icone, f"{entree.chiffre}  {entree.titre}"
            )

            def ouvrir_module(
                identifiant: str = entree.identifiant, application: object = app
            ) -> None:
                ouvrir(application, identifiant)

            actions.append((nom, ouvrir_module, entree.raccourci))
        ecran = app.screen
        if hasattr(ecran, "action_retour"):

            def revenir(cible: object = ecran) -> None:
                cible.action_retour()  # type: ignore[attr-defined]

            actions.append((etiquette_app(app, "retour", "Retour"), revenir, "Esc"))
        if getattr(app.api, "jeton", None):

            def sortir(application: object = app) -> None:
                lancer_deconnexion(application)

            actions.append(
                (etiquette_app(app, "deconnexion", "Déconnexion"), sortir, "sortie")
            )
        return actions

    async def discover(self) -> Hits:
        for nom, callback, aide in self._actions():
            yield DiscoveryHit(nom, callback, help=aide or None)

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for nom, callback, aide in self._actions():
            score = matcher.match(nom)
            if score > 0:
                yield Hit(
                    score,
                    matcher.highlight(nom),
                    callback,
                    help=aide or None,
                    text=nom,
                )
