"""Émet une licence pour une officine déjà enregistrée (SA-07).

Usage (depuis la racine du projet) :
    python -m console.scripts.creer_licence \
        --officine-id 1 --operateur admin \
        --formule essai --expire-le 2027-11-12

La clé est affichée **une seule fois** ; la base ne garde que son empreinte
SHA-256 et ses 4 derniers caractères. Le geste est écrit dans `journal_console`.
"""
from __future__ import annotations

import argparse
import sys

from console import base_donnees, config, parc


def _analyser_arguments() -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(
        description="Émet une licence et affiche la clé une seule fois."
    )
    analyseur.add_argument(
        "--officine-id", type=int, required=True, help="Identifiant local de l'officine."
    )
    analyseur.add_argument(
        "--operateur",
        required=True,
        help="Nom de l'opérateur Super admin qui émet la licence.",
    )
    analyseur.add_argument(
        "--formule",
        choices=parc.FORMULES,
        default="essai",
        help="Formule de la licence (essai par défaut).",
    )
    analyseur.add_argument(
        "--expire-le",
        required=True,
        help="Date d'expiration au format AAAA-MM-JJ.",
    )
    return analyseur.parse_args()


def main() -> None:
    arguments = _analyser_arguments()
    try:
        config.verifier_secret()
    except RuntimeError as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)

    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        operateur = conn.execute(
            "SELECT actif FROM operateurs WHERE nom_utilisateur = ?",
            (arguments.operateur.strip().lower(),),
        ).fetchone()
        if operateur is None or not operateur["actif"]:
            print("Erreur : opérateur inconnu ou désactivé.")
            sys.exit(1)
        licence_id, cle = parc.emettre_licence(
            conn,
            arguments.officine_id,
            formule=arguments.formule,
            expire_le=arguments.expire_le,
            operateur=arguments.operateur,
        )
    except parc.ErreurParc as exc:
        print(f"Erreur : {exc}")
        sys.exit(1)
    finally:
        conn.close()

    print(f"Licence {licence_id} émise pour l'officine {arguments.officine_id}.")
    print(cle)
    print("Notez cette clé maintenant : elle ne sera plus jamais affichée.")


if __name__ == "__main__":
    main()
