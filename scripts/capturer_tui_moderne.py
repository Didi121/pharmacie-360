"""Régénère les captures « après » du terminal (accueil, stock, caisse).

Usage : ``python -m scripts.capturer_tui_moderne``

Les SVG sont produits par ``App.save_screenshot`` (Textual, sans affichage).
Le mode d'icônes reste ``unicode`` : hors terminal, ``PHARMA_ICONES=auto``
n'envoie pas les glyphes Nerd Font, qui s'afficheraient en carrés.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

MEDICAMENTS = [
    {
        "id": 1, "code": "CIP-100", "nom": "Paracétamol 500", "forme": "comprimé",
        "stock": 48, "seuil_alerte": 10, "prix_vente_min": 200,
        "date_peremption": "2028-06-01", "liste": "2",
    },
    {
        "id": 2, "code": "CIP-200", "nom": "Amoxicilline 500", "forme": "gélule",
        "stock": 0, "seuil_alerte": 5, "prix_vente_min": 1500,
        "date_peremption": "2026-11-20", "liste": "1",
    },
    {
        "id": 3, "code": "CIP-300", "nom": "Sérum physiologique", "forme": "solution",
        "stock": 3, "seuil_alerte": 8, "prix_vente_min": 800,
        "date_peremption": "2027-01-15", "liste": "",
    },
    {
        "id": 4, "code": "CIP-400", "nom": "Ibuprofène 400", "forme": "comprimé",
        "stock": 12, "seuil_alerte": 6, "prix_vente_min": 450,
        "date_peremption": "2026-10-01", "liste": "2",
    },
]


class ApiCapture:
    """Données fixes, pour que la capture ne dépende pas du serveur."""

    jeton = "jeton-capture"
    modules = ["stock", "caisse", "tableau", "produits", "journal", "chat"]
    permissions = ["entree_stock", "voir_prix_achat", "gerer_produits_controles"]
    nom_utilisateur = "dr.test"
    role = "pharmacien"

    async def sante(self) -> dict:
        return {"monnaie": {"code": "XOF", "symbole": "FCFA", "divisions": 1}}

    async def lister_medicaments(self, _recherche: str = "") -> list[dict]:
        return list(MEDICAMENTS)

    async def alertes(self) -> list[dict]:
        return [m for m in MEDICAMENTS if m["stock"] <= m["seuil_alerte"]]

    async def peremptions(self) -> list[dict]:
        return [
            {"id": 2, "date_peremption": "2026-11-20", "jours_restants": 9},
            {"id": 4, "date_peremption": "2026-10-01", "jours_restants": -41},
        ]

    def formater_prix(self, prix: int) -> str:
        return f"{prix} FCFA"


async def capturer() -> None:
    from client_terminal.ecrans.accueil import EcranAccueil
    from client_terminal.main import PharmacieApp

    dossier = Path("captures")
    dossier.mkdir(exist_ok=True)
    app = PharmacieApp()
    app.api = ApiCapture()
    async with app.run_test(size=(120, 40)) as pilote:
        await pilote.pause()
        pilote.app.save_screenshot(filename="tui-moderne-connexion-apres.svg", path=dossier)
        await pilote.app.push_screen(EcranAccueil("dr.test", "pharmacien"))
        await pilote.pause()
        pilote.app.save_screenshot(filename="tui-moderne-accueil-apres.svg", path=dossier)
        await pilote.press("1")
        await pilote.pause()
        pilote.app.save_screenshot(filename="tui-moderne-stock-apres.svg", path=dossier)
        await pilote.press("escape")
        await pilote.pause()
        await pilote.press("2")
        await pilote.pause()
        ecran = pilote.app.screen
        ecran.selection = "1"
        ecran.ajouter_au_panier()
        await pilote.pause()
        pilote.app.save_screenshot(filename="tui-moderne-caisse-apres.svg", path=dossier)


def main() -> None:
    asyncio.run(capturer())


if __name__ == "__main__":
    main()
