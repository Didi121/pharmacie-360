"""Vérifie que l'interface terminal ne se fige jamais pendant un appel réseau (TUI-07).

Simule un réseau TRÈS LENT (2 secondes par réponse) et vérifie que l'interface
répond immédiatement pendant que la requête est encore en cours.

Usage (aucun serveur nécessaire — les appels sont simulés) :
    python -m scripts.verifier_reactivite
"""
import asyncio
import sys
import time

from client_terminal.api_client import ClientApi
from client_terminal.main import PharmacieApp

MEDICAMENTS = [
    {"id": 1, "code": "CIP-001", "nom": "Paracétamol", "forme": "comprimé",
     "stock": 10, "seuil_alerte": 5, "prix_vente_min": 300, "prix_achat_min": 150,
     "dosage": "500 mg", "cree_le": "", "modifie_le": ""},
    {"id": 2, "code": "CIP-002", "nom": "Sirop toux", "forme": "sirop",
     "stock": 4, "seuil_alerte": 5, "prix_vente_min": 2000, "prix_achat_min": 1000,
     "dosage": "100 ml", "cree_le": "", "modifie_le": ""},
]


class ClientApiLent(ClientApi):
    """Le même client, mais chaque réponse met 2 secondes (réseau très lent)."""

    async def sante(self) -> dict:
        await asyncio.sleep(2.0)
        self.monnaie = {"code": "XOF", "symbole": "FCFA", "divisions": 1}
        return {"etat": "ok", "monnaie": self.monnaie}

    async def connexion(self, nom_utilisateur: str, mot_de_passe: str) -> dict:
        await asyncio.sleep(2.0)
        self.jeton = "jeton-simule"
        self.role = "pharmacien"
        self.modules = ["stock", "caisse", "chat"]
        return {"jeton": "jeton-simule", "nom_utilisateur": nom_utilisateur,
                "role": "pharmacien", "modules": self.modules}

    async def lister_medicaments(self, recherche: str = "") -> list[dict]:
        await asyncio.sleep(2.0)
        if recherche:
            return [m for m in MEDICAMENTS if recherche.lower() in m["nom"].lower() or recherche.lower() in m["code"].lower()]
        return MEDICAMENTS


async def attendre_ecran(pilot, nom: str, essais: int = 200) -> None:
    for _ in range(essais):
        if pilot.app.screen.__class__.__name__ == nom:
            # Laisser la mise en page de l'écran se terminer avant d'y cliquer.
            await pilot.pause(delay=0.3)
            return
        await pilot.pause(delay=0.05)
    raise AssertionError(f"Écran « {nom} » jamais apparu.")


async def verifier() -> int:
    app = PharmacieApp()
    app.api = ClientApiLent()  # réseau lent simulé AVANT le montage des écrans
    async with app.run_test(size=(100, 30)) as pilot:
        await attendre_ecran(pilot, "EcranConnexion")
        print("Réseau simulé : 2 secondes par réponse.")

        # Connexion (lente, mais l'interface reste là)
        app.screen.query_one("#nom").value = "dr.demo"
        app.screen.query_one("#mot_de_passe").value = "motdepasse123"
        await pilot.click("#connexion")
        await attendre_ecran(pilot, "EcranAccueil")
        print("1. Connexion lente → accueil (l'écran a attendu sans geler) ✓")

        # PENDANT le chargement du stock (2 s), Échap doit répondre immédiatement.
        await pilot.click("#stock")
        await attendre_ecran(pilot, "EcranStock")
        debut = time.monotonic()
        await pilot.press("escape")
        await attendre_ecran(pilot, "EcranAccueil")
        delai = time.monotonic() - debut
        assert delai < 1.5, f"L'interface a mis {delai:.2f} s à répondre : elle était figée !"
        print(f"2. Retour instantané pendant l'appel lent : {delai:.2f} s (< 1,5 s) ✓")

        # La saisie au clavier doit rester réactive pendant une requête en cours.
        await pilot.click("#stock")
        await attendre_ecran(pilot, "EcranStock")
        debut = time.monotonic()
        await pilot.click("#recherche")
        await pilot.press("p")
        delai = time.monotonic() - debut
        assert delai < 1.5, f"La saisie a mis {delai:.2f} s : interface figée !"
        print(f"3. Saisie réactive pendant l'appel lent : {delai:.2f} s ✓")

        # La réponse finit par arriver et s'affiche (sans erreur malgré le départ).
        await pilot.pause(delay=3.0)
        tableau = app.screen.query_one("#tableau")
        assert tableau.row_count == 2, f"Attendu 2 lignes, obtenu {tableau.row_count}."
        print("4. Réponse lente finalement affichée : 2 lignes ✓")

        # Quitter un écran PENDANT une requête ne provoque aucune erreur.
        await pilot.click("#recherche")
        await pilot.press("s", "i", "r")
        await pilot.press("escape")          # on part pendant que la recherche part
        await attendre_ecran(pilot, "EcranAccueil")
        await pilot.pause(delay=3.0)
        print("5. Écran quitté pendant une requête : aucune erreur ✓")

        print("\n✅ TUI-07 vérifié : l'interface ne se fige jamais.")
    return 0


def main() -> None:
    sys.exit(asyncio.run(verifier()))


if __name__ == "__main__":
    main()
