"""Navigation commune : menu d'accueil, barre latérale, palette de commandes.

Les modules affichés suivent les cases cochées (``api.modules``) et, pour le
registre, la permission ``gerer_produits_controles``. Le client ne décide pas
du droit : il cache l'entrée. Le serveur refuse quand même un appel direct.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EntreeModule:
    """Une entrée de menu : identifiant stable, chiffre du raccourci, droit requis."""

    identifiant: str
    chiffre: str
    titre: str
    detail: str
    icone: str
    module: str | None = None
    permission: str | None = None
    raccourci: str = ""
    variante: str = "default"

    def autorisee(self, api: object) -> bool:
        modules = getattr(api, "modules", None) or []
        permissions = getattr(api, "permissions", None) or []
        if self.permission is not None and self.permission not in permissions:
            return False
        if self.module is not None and self.module not in modules:
            return False
        return True


ENTREES: tuple[EntreeModule, ...] = (
    EntreeModule("stock", "1", "Stock", "Stock", "stock", module="stock", raccourci="1 · F3", variante="primary"),
    EntreeModule(
        "vente", "2", "Caisse", "Caisse — nouvelle vente", "caisse",
        module="caisse", raccourci="2 · F2", variante="success",
    ),
    EntreeModule(
        "alertes", "3", "Alertes", "Alertes de stock", "alertes",
        module="tableau", raccourci="3", variante="warning",
    ),
    EntreeModule(
        "produits", "4", "Produits", "Produits (ajouter / modifier / supprimer)",
        "produits", module="produits", raccourci="4 · F4",
    ),
    EntreeModule("journal", "5", "Journal", "Journal d'audit", "journal", module="journal", raccourci="5"),
    EntreeModule(
        "registre", "6", "Registre", "Registre des stupéfiants", "registre",
        permission="gerer_produits_controles", raccourci="6",
    ),
    EntreeModule("assistant", "7", "Assistant", "Assistant IA", "assistant", module="chat", raccourci="7"),
    EntreeModule(
        "commandes", "8", "Commandes", "Commandes fournisseurs", "commande",
        module="commandes", raccourci="8",
    ),
    EntreeModule(
        "ventes", "9", "Ventes", "Ventes et factures", "facture",
        module="ventes", raccourci="9",
    ),
    EntreeModule(
        "comptes", "0", "Comptes", "Comptes et accès", "utilisateur",
        module="comptes", raccourci="0",
    ),
)


def entrees_visibles(api: object) -> list[EntreeModule]:
    """Les entrées que ce compte a le droit de voir."""
    return [entree for entree in ENTREES if entree.autorisee(api)]


def identifiant_courant(ecran: object) -> str:
    """L'identifiant de module de l'écran affiché, ou une chaîne vide."""
    nom = type(ecran).__name__
    if nom == "EcranStock":
        return "alertes" if getattr(ecran, "en_alerte", False) else "stock"
    return {
        "EcranVente": "vente",
        "EcranOrdonnance": "vente",
        "EcranProduits": "produits",
        "EcranJournal": "journal",
        "EcranRegistre": "registre",
        "EcranAssistant": "assistant",
        "EcranCommandes": "commandes",
        "EcranReceptionCommande": "commandes",
        "EcranVentes": "ventes",
        "EcranComptes": "comptes",
    }.get(nom, "")


def ouvrir(app: object, identifiant: str) -> bool:
    """Empile l'écran du module si le compte y a droit. Retourne False sinon."""
    if identifiant == "deconnexion":
        lancer_deconnexion(app)
        return True
    entree = next((e for e in ENTREES if e.identifiant == identifiant), None)
    if entree is None or not entree.autorisee(getattr(app, "api", None)):
        return False
    ecran = _construire(identifiant)
    if ecran is None:
        return False
    app.push_screen(ecran)  # type: ignore[attr-defined]
    return True


def lancer_deconnexion(app: object) -> None:
    """Révoque la session et revient à l'écran de connexion, quel que soit l'écran ouvert."""

    async def tache() -> None:
        api = app.api  # type: ignore[attr-defined]
        try:
            await api.deconnexion()
        except Exception:
            if getattr(api, "jeton", None) is not None:
                try:
                    api.jeton = None
                except Exception:
                    pass
        app.sub_title = "Gestion de pharmacie — terminal"  # type: ignore[attr-defined]
        pile = app.screen_stack  # type: ignore[attr-defined]
        while type(app.screen).__name__ != "EcranConnexion" and len(pile) > 1:  # type: ignore[attr-defined]
            app.pop_screen()  # type: ignore[attr-defined]
            pile = app.screen_stack  # type: ignore[attr-defined]

    app.run_worker(tache(), group="deconnexion", exclusive=True)  # type: ignore[attr-defined]


def _construire(identifiant: str):
    """Importe l'écran au moment de l'ouverture (évite les imports circulaires)."""
    if identifiant == "stock":
        from .ecrans.stock import EcranStock
        return EcranStock()
    if identifiant == "vente":
        from .ecrans.vente import EcranVente
        return EcranVente()
    if identifiant == "alertes":
        from .ecrans.stock import EcranStock
        return EcranStock(en_alerte=True)
    if identifiant == "produits":
        from .ecrans.produits import EcranProduits
        return EcranProduits()
    if identifiant == "journal":
        from .ecrans.journal import EcranJournal
        return EcranJournal()
    if identifiant == "registre":
        from .ecrans.registre import EcranRegistre
        return EcranRegistre()
    if identifiant == "assistant":
        from .ecrans.assistant import EcranAssistant
        return EcranAssistant()
    if identifiant == "commandes":
        from .ecrans.commandes import EcranCommandes
        return EcranCommandes()
    if identifiant == "ventes":
        from .ecrans.ventes import EcranVentes
        return EcranVentes()
    if identifiant == "comptes":
        from .ecrans.comptes import EcranComptes
        return EcranComptes()
    return None
