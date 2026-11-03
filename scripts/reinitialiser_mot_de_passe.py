"""Réinitialise le mot de passe d'un compte existant (mot de passe perdu).

Usage (depuis la racine du projet) :
    python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mot_de_passe>

Le nouveau mot de passe est haché (bcrypt) avant stockage, et l'opération est
consignée dans le journal d'audit.
"""
import sys

from serveur.core import base_donnees, securite


def main() -> None:
    if len(sys.argv) != 3:
        print(
            "Usage : python -m scripts.reinitialiser_mot_de_passe "
            "<nom> <nouveau_mot_de_passe>"
        )
        sys.exit(2)

    nom, nouveau = sys.argv[1], sys.argv[2]

    try:
        nom_normalise = securite.valider_nom_utilisateur(nom)
        securite.valider_mot_de_passe(nouveau)
    except ValueError as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)

    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        hache = securite.hacher_mot_de_passe(nouveau)
        with base_donnees.transaction(conn):
            curseur = conn.execute(
                "UPDATE utilisateurs SET mot_de_passe_hash = ? WHERE nom_utilisateur = ?",
                (hache, nom_normalise),
            )
            if curseur.rowcount == 0:
                print(f"Erreur : aucun compte nommé « {nom_normalise} ».")
                sys.exit(1)
            securite.journaliser_sans_commit(
                conn, None, "reinitialisation_mot_de_passe",
                f"Réinitialisation du mot de passe de « {nom_normalise} »",
            )
        print(f"Mot de passe de « {nom_normalise} » réinitialisé.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
