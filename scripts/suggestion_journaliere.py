"""Suggestion automatique de commande, à exécuter chaque fin de journée.

Usage (cron 22:30 quotidien — voir GUIDE-MAINTENANCE §3) :
    python -m scripts.suggestion_journaliere

Calcule la suggestion (produits à réapprovisionner) et la consigne dans le
journal d'audit sous l'action « suggestion_commande ». L'administrateur la
retrouve aussi à tout moment dans l'écran 📦 Commandes.
"""
import sys

from serveur.core import base_donnees, commandes, securite


def main() -> None:
    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        suggestions = commandes.suggestions(conn)
        if not suggestions:
            resume = "aucun produit à commander (le stock couvre les besoins)"
        else:
            resume = "; ".join(
                f"{s['nom']} +{s['a_commander']} chez {s['fournisseur_nom']}"
                for s in suggestions[:20]
            )
            if len(suggestions) > 20:
                resume += f" (et {len(suggestions) - 20} autres)"
        securite.journaliser(conn, None, "suggestion_commande", resume)
        print(f"Suggestion de fin de journée : {resume}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
