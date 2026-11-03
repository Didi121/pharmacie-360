"""Crée un compte utilisateur directement dans la base (y compris le premier).

Usage (depuis la racine du projet) :
    python -m scripts.creer_compte <nom> <mot_de_passe> <pharmacien|vendeur>

Exemple :
    python -m scripts.creer_compte dr.konate monmotdepasse123 pharmacien
"""
import sys

from serveur.core import base_donnees, securite


def main() -> None:
    if len(sys.argv) != 4:
        print(
            "Usage : python -m scripts.creer_compte <nom> <mot_de_passe> <pharmacien|vendeur>"
        )
        sys.exit(1)
    nom, mot_de_passe, role = sys.argv[1], sys.argv[2], sys.argv[3]
    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        identifiant = securite.creer_utilisateur(conn, nom, mot_de_passe, role)
    except ValueError as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)
    finally:
        conn.close()
    print(f"Compte créé : {nom.strip().lower()} (rôle : {role}, id : {identifiant}).")


if __name__ == "__main__":
    main()
