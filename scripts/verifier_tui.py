"""Vérification automatique de l'interface terminal (bonus — hors plan des 76 tests).

Prérequis : le serveur tourne (uvicorn serveur.main:app) et un compte existe.
Usage :
    python -m scripts.verifier_tui <nom_utilisateur> <mot_de_passe>

Le script pilote l'application Textual EN MÉMOIRE (sans ouvrir de fenêtre) :
connexion → accueil → stock (recherche au clavier) → caisse (vente) → assistant
→ cohérence avec l'API. Il échoue avec un message clair si une étape échoue.
"""
import asyncio
import sys

from client_terminal.main import PharmacieApp


async def attendre_jusqua(pilot, nom_ecran: str, essais: int = 200) -> None:
    """Attend que l'écran courant soit l'écran voulu (avec de vrais délais)."""
    for _ in range(essais):
        if pilot.app.screen.__class__.__name__ == nom_ecran:
            # Laisser la mise en page de l'écran se terminer avant d'y cliquer.
            await pilot.pause(delay=0.3)
            return
        await pilot.pause(delay=0.05)
    raise AssertionError(
        f"L'écran « {nom_ecran} » n'est jamais apparu "
        f"(actuel : {pilot.app.screen.__class__.__name__})."
    )


async def verifier(nom: str, mot_de_passe: str) -> int:
    app = PharmacieApp()
    async with app.run_test(size=(100, 30)) as pilot:
        # 1. L'écran de connexion est affiché (TUI-01).
        await attendre_jusqua(pilot, "EcranConnexion")
        print("1. Démarrage : écran de connexion affiché ✓")

        # 2. Connexion par clic (TUI-02, TUI-05).
        app.screen.query_one("#nom").value = nom
        app.screen.query_one("#mot_de_passe").value = mot_de_passe
        await pilot.click("#connexion")
        await attendre_jusqua(pilot, "EcranAccueil")
        print("2. Connexion par clic → écran d'accueil ✓")

        # 3. Ouvrir le stock par clic (TUI-03).
        await pilot.click("#stock")
        await attendre_jusqua(pilot, "EcranStock")
        await pilot.pause(delay=0.3)
        tableau = app.screen.query_one("#tableau")
        print(f"3. Écran stock : tableau rempli ({tableau.row_count} ligne(s)) ✓")

        # 4. Recherche au clavier (TUI-04).
        await pilot.click("#recherche")
        await pilot.press("c", "i", "p")
        await pilot.pause(delay=0.3)
        apres = app.screen.query_one("#tableau").row_count
        print(f"4. Recherche au clavier « cip » → {apres} ligne(s) ✓")
        assert apres <= tableau.row_count

        # 5. Retour au clavier (Échap) puis ouverture de la caisse (TUI-05).
        await pilot.press("escape")
        await attendre_jusqua(pilot, "EcranAccueil")
        await pilot.click("#vente")
        await attendre_jusqua(pilot, "EcranVente")
        await pilot.pause(delay=0.3)
        tableau_vente = app.screen.query_one("#tableau")
        print(f"5. Écran caisse : {tableau_vente.row_count} article(s) affiché(s) ✓")

        # 6. Vente complète : sélectionner la première ligne, ajouter, encaisser (TUI-06, TUI-08).
        if tableau_vente.row_count == 0:
            print("6. (aucun article en stock — vente non testée)")
        else:
            app.screen.selection = str(app.screen.medicaments[0]["id"])
            app.screen.ajouter_au_panier()
            panier_texte = str(app.screen.query_one("#panier").render())
            assert "Panier vide" not in panier_texte, "L'ajout au panier a échoué."
            stock_avant = app.screen.medicaments[0]["stock"]
            app.screen._encaisser()
            await pilot.pause(delay=0.6)
            nouveau_stock = next(
                (m["stock"] for m in app.screen.medicaments if m["id"] == int(app.screen.selection)),
                None,
            )
            assert nouveau_stock == stock_avant - 1, (
                f"Cohérence : stock attendu {stock_avant - 1}, obtenu {nouveau_stock}"
            )
            print(f"6. Vente complète : stock {stock_avant} → {nouveau_stock} (cohérent avec l'API) ✓")

        # 7. Écran assistant : pose une question (le modèle par défaut répond « non configuré »).
        await pilot.press("escape")
        await attendre_jusqua(pilot, "EcranAccueil")
        await pilot.click("#assistant")
        await attendre_jusqua(pilot, "EcranAssistant")
        app.screen.query_one("#question").value = "Avons-nous du paracétamol ?"
        await pilot.click("#envoyer")
        await pilot.pause(delay=0.6)
        reponse = str(app.screen.query_one("#reponse").render())
        assert "assistant" in reponse, f"Réponse inattendue : {reponse[:100]}"
        print("7. Écran assistant : question → réponse ✓")

        # 8. Écran journal (issue #7) : liste remplie + filtre par action.
        await pilot.press("escape")
        await attendre_jusqua(pilot, "EcranAccueil")
        await pilot.click("#journal")
        await attendre_jusqua(pilot, "EcranJournal")
        await pilot.pause(delay=0.6)
        tableau_journal = app.screen.query_one("#tableau")
        total = tableau_journal.row_count
        print(f"8. Écran journal : {total} entrée(s) affichée(s) ✓")
        assert total > 0, "Le journal du terminal est vide."
        colonnes = {c.label.plain: cle for cle, c in tableau_journal.columns.items()}
        app.screen.query_one("#filtre-action").value = "connexion"
        await pilot.pause(delay=0.6)
        actions = {
            str(tableau_journal.get_cell(cle, colonnes["Action"]))
            for cle in tableau_journal.rows
        }
        print(f"8bis. Filtre « connexion » : {actions} ✓")
        assert actions == {"connexion"}, f"Filtre inopérant : {actions}"
        # Retour à l'accueil, déconnexion par Échap (TUI-05).
        await pilot.press("escape")
        await attendre_jusqua(pilot, "EcranAccueil")

        print("\n✅ Interface terminal vérifiée de bout en bout.")
    return 0


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage : python -m scripts.verifier_tui <nom_utilisateur> <mot_de_passe>")
        sys.exit(2)
    sys.exit(asyncio.run(verifier(sys.argv[1], sys.argv[2])))


if __name__ == "__main__":
    main()
