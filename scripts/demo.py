"""Démonstration du cœur métier sur une base TEMPORAIRE.

Usage (depuis la racine du projet) :
    python -m scripts.demo

Aucune donnée réelle n'est touchée : la base est créée dans un dossier
temporaire puis supprimée à la fin.
"""
import tempfile
from pathlib import Path

from serveur.core import base_donnees, config, securite, stock, ventes


def formater(montant_min: int) -> str:
    """Affiche un montant (unités mineures) avec la monnaie configurée."""
    valeur = montant_min / config.DIVISIONS_MONNAIE
    if config.DIVISIONS_MONNAIE == 1:
        return f"{valeur:,.0f} {config.SYMBOLE_MONNAIE}".replace(",", " ")
    return f"{valeur:,.2f} {config.SYMBOLE_MONNAIE}".replace(",", " ")


def main() -> None:
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "demo.db"
        base_donnees.initialiser_base(chemin)
        conn = base_donnees.connexion(chemin)
        try:
            print("=== Démo du cœur métier (base temporaire) ===\n")

            identifiant = securite.creer_utilisateur(conn, "dr.konate", "motdepasse123", "pharmacien")
            print(f"1. Compte créé : dr.konate (pharmacien, id {identifiant})")
            securite.authentifier(conn, "dr.konate", "motdepasse123")
            print("2. Connexion réussie (mot de passe vérifié par bcrypt, jamais stocké en clair).\n")

            p1 = stock.ajouter_medicament(
                conn, code="CIP-001", nom="Paracétamol 500", dosage="500 mg", forme="comprimé",
                prix_achat_min=150, prix_vente_min=300, stock=100, seuil_alerte=20,
                utilisateur_id=identifiant,
            )
            p2 = stock.ajouter_medicament(
                conn, code="CIP-002", nom="Sirop toux", dosage="100 ml", forme="sirop",
                prix_achat_min=1000, prix_vente_min=2000, stock=10, seuil_alerte=10,
                utilisateur_id=identifiant,
            )
            print("3. Médicaments ajoutés : « Paracétamol 500 » et « Sirop toux ».\n")

            vente = ventes.enregistrer_vente(
                conn,
                [{"medicament_id": p1, "quantite": 3}, {"medicament_id": p2, "quantite": 2}],
                identifiant,
            )
            print(f"4. Vente enregistrée : total {formater(vente['total_min'])} (3 × paracétamol + 2 × sirop).")
            print(f"5. Stock restant : paracétamol {stock.obtenir_medicament(conn, p1)['stock']}, "
                  f"sirop {stock.obtenir_medicament(conn, p2)['stock']}.\n")

            try:
                ventes.enregistrer_vente(conn, [{"medicament_id": p2, "quantite": 100}], identifiant)
            except ventes.ErreurVente as exc:
                print(f"6. Vente refusée (stock insuffisant) : « {exc} » — rien n'a été modifié.\n")

            alertes = stock.lister_alertes(conn)
            print("7. Alertes de stock (sirop sous le seuil) :",
                  [m["nom"] for m in alertes], "\n")

            stock.reapprovisionner(
                conn, p2, 40, utilisateur_id=identifiant,
                numero_lot="LOT-DEMO", date_peremption="2028-12-31",
            )
            print(f"8. Réapprovisionnement : +40 sirops → stock {stock.obtenir_medicament(conn, p2)['stock']}.\n")

            print("9. Statistiques :", ventes.statistiques(conn))
            print("10. Journal d'audit (3 dernières entrées) :")
            for entree in conn.execute("SELECT action, details FROM journal ORDER BY id DESC LIMIT 3"):
                print(f"    - {entree['action']} : {entree['details']}")
        finally:
            conn.close()
    print("\nBase temporaire supprimée — aucune donnée réelle n'a été touchée.")


if __name__ == "__main__":
    main()
