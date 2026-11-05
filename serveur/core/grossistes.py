"""Grossistes répartiteurs du Bénin préchargés au démarrage du serveur.

Les cinq grossistes cités par l'ABMed sont insérés à l'initialisation de la
base, uniquement si aucun fournisseur du même nom n'existe déjà (comparaison
sans casse ni espaces). Insertion pure : aucune fiche existante n'est modifiée
ni supprimée, et les fiches créées n'ont ni téléphone ni e-mail.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .base_donnees import connexion

# Les cinq grossistes répartiteurs cités par l'ABMed (issue #22).
GROSSISTES_PAR_DEFAUT = ("UBPHAR", "UBIPHARM", "GAPOB", "SOBAPS", "LABOREX")


def _cle_nom(nom: str) -> str:
    """Clé de comparaison d'un nom : sans casse ni espaces.

    « Laborex », « LABOREX », «  laborex  » et « LA BOREX » désignent la même
    fiche : la comparaison ignore la casse et tous les espaces (intérieurs
    compris), pour ne jamais créer de doublon.
    """
    return "".join(nom.split()).casefold()


def inserer_grossistes_manquants(conn: sqlite3.Connection) -> list[str]:
    """Insère les grossistes par défaut encore absents, sans rien écraser.

    Renvoie la liste des noms effectivement insérés. Aucune fiche existante
    n'est touchée : un nom déjà présent (casse et espaces ignorés) garde son
    téléphone et son e-mail, et n'est pas dupliqué. Rien n'est écrit dans le
    journal : c'est un chargement de départ, pas une action d'un utilisateur.

    L'appelant valide la transaction : la fonction peut rejoindre une
    transaction en cours (ex. l'initialisation de la base au démarrage).
    """
    presentes = {
        _cle_nom(ligne["nom"])
        for ligne in conn.execute("SELECT nom FROM fournisseurs")
    }
    inserees = []
    for nom in GROSSISTES_PAR_DEFAUT:
        if _cle_nom(nom) in presentes:
            continue
        conn.execute("INSERT INTO fournisseurs (nom) VALUES (?)", (nom,))
        presentes.add(_cle_nom(nom))
        inserees.append(nom)
    return inserees


def initialiser_grossistes(chemin: Path | None = None) -> list[str]:
    """Ouvre la base, insère les grossistes manquants et valide.

    Appelé au démarrage du serveur, juste après base_donnees.initialiser_base
    (les tables existent donc déjà). Comme pour la connexion, le chemin est
    relu à chaque appel : les tests peuvent rediriger la base vers un fichier
    temporaire.
    """
    conn = connexion(chemin)
    try:
        inserees = inserer_grossistes_manquants(conn)
        conn.commit()
        return inserees
    finally:
        conn.close()
