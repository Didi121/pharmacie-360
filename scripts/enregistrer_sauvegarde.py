"""Trace locale d'une sauvegarde (SA-04, issue #55).

Appelé par ``scripts/sauvegarde.sh`` APRÈS la copie SQLite :

    python -m scripts.enregistrer_sauvegarde <fichier> [--echec]

- Écrit une ligne dans ``evenements_sauvegarde`` (nom relatif, taille,
  empreinte SHA-256, code d'erreur fermé) et une ligne de journal.
- Ne supprime jamais le fichier copié : si cette écriture échoue, le script
  appelant conserve la copie et sort quand même en succès.
- ``--echec`` trace une copie qui n'a pas pu être faite
  (``sauvegarde_echouee``), sans texte d'exception.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from serveur.core import base_donnees, sauvegardes


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(
        description="Trace locale d'une sauvegarde Pharmacie 360."
    )
    parseur.add_argument("fichier", help="fichier de sauvegarde (chemin ou nom)")
    parseur.add_argument(
        "--echec",
        action="store_true",
        help="la copie a échoué : enregistrer sauvegarde_echouee",
    )
    arguments = parseur.parse_args(argv)

    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        evenement = sauvegardes.enregistrer_evenement(
            conn,
            fichier=Path(arguments.fichier),
            succes=not arguments.echec,
        )
    finally:
        conn.close()

    if evenement["succes"]:
        print(
            "Sauvegarde tracée : "
            f"{evenement['fichier']} ({evenement['taille_octets']} octets)"
        )
    else:
        print(
            "Échec de sauvegarde tracé : "
            f"{evenement['fichier']} ({evenement['code_erreur']})"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
