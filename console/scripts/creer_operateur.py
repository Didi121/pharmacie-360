"""Crée un opérateur Super admin dans la base de la console (SA-06).

Usage (depuis la racine du projet) :
    python -m console.scripts.creer_operateur <nom> <mot_de_passe>

Le mot de passe est haché avec bcrypt. En mode prod, `CONSOLE_SECRET` doit
être défini et faire au moins 32 caractères, comme pour le démarrage de la
console.
"""
import sys

from console import base_donnees, config, securite


def main() -> None:
    if len(sys.argv) != 3:
        print(
            "Usage : python -m console.scripts.creer_operateur "
            "<nom> <mot_de_passe>"
        )
        sys.exit(2)

    nom, mot_de_passe = sys.argv[1], sys.argv[2]

    try:
        config.verifier_secret()
    except RuntimeError as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)

    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        identifiant = securite.creer_operateur(conn, nom, mot_de_passe)
    except (ValueError, securite.NomDejaPris) as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)
    finally:
        conn.close()

    print(
        f"Opérateur créé : {nom.strip().lower()} (id : {identifiant})."
    )


if __name__ == "__main__":
    main()
