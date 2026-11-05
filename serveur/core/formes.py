"""Catalogue des formes galéniques (comprimé, sirop…).

Les formes sont des suggestions à la création d'une référence. Le champ
`medicaments.forme` reste un texte libre : on ne le vide jamais. Au démarrage,
chaque forme déjà écrite sur un médicament est copiée dans le catalogue
(sans doublon, casse et espaces ignorés).
"""
from __future__ import annotations

import sqlite3
import unicodedata

from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurForme(Exception):
    """Problème métier sur une forme galénique."""


def _normaliser(nom: str) -> str:
    """Compare sans tenir compte de la casse ni des espaces autour."""
    return " ".join(str(nom).strip().split()).casefold()


def _cle_unique(nom: str) -> str:
    """Clé de dédoublonnage : casse et accents ignorés, espaces réduits."""
    texte = _normaliser(nom)
    decomp = unicodedata.normalize("NFD", texte)
    return "".join(c for c in decomp if unicodedata.category(c) != "Mn")


def assurer_catalogue(conn: sqlite3.Connection) -> int:
    """Crée la table si besoin et y copie les formes déjà sur les médicaments.

    Renvoie le nombre de formes nouvellement ajoutées. Idempotent.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS formes (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            nom     TEXT NOT NULL UNIQUE,
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    existantes = {
        _cle_unique(ligne["nom"])
        for ligne in conn.execute("SELECT nom FROM formes")
    }
    ajoutees = 0
    for ligne in conn.execute(
        "SELECT DISTINCT TRIM(forme) AS nom FROM medicaments "
        "WHERE forme IS NOT NULL AND TRIM(forme) != ''"
    ):
        nom = ligne["nom"]
        cle = _cle_unique(nom)
        if not cle or cle in existantes:
            continue
        try:
            conn.execute("INSERT INTO formes (nom) VALUES (?)", (nom.strip(),))
            existantes.add(cle)
            ajoutees += 1
        except sqlite3.IntegrityError:
            continue
    return ajoutees


def lister_formes(conn: sqlite3.Connection) -> list[dict]:
    """Liste triée des formes du catalogue."""
    assurer_catalogue(conn)
    return [
        dict(ligne)
        for ligne in conn.execute(
            "SELECT id, nom, cree_le FROM formes ORDER BY nom COLLATE NOCASE"
        )
    ]


def ajouter_forme(
    conn: sqlite3.Connection,
    nom: str,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Ajoute une forme. Doublon (casse/espaces) → ErreurForme en français."""
    assurer_catalogue(conn)
    nom_propre = " ".join(str(nom).strip().split())
    if not nom_propre:
        raise ErreurForme("Le nom de la forme est obligatoire.")
    cle = _cle_unique(nom_propre)
    for ligne in conn.execute("SELECT id, nom FROM formes"):
        if _cle_unique(ligne["nom"]) == cle:
            raise ErreurForme(f"La forme « {ligne['nom']} » existe déjà.")
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO formes (nom) VALUES (?)", (nom_propre,)
            )
            journaliser_sans_commit(
                conn, utilisateur_id, "ajout_forme",
                f"Forme « {nom_propre} » ajoutée au catalogue",
            )
            identifiant = int(curseur.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise ErreurForme(f"La forme « {nom_propre} » existe déjà.") from exc
    ligne = conn.execute(
        "SELECT id, nom, cree_le FROM formes WHERE id = ?", (identifiant,)
    ).fetchone()
    return dict(ligne)


def assurer_forme(conn: sqlite3.Connection, nom: str) -> None:
    """Si le nom n'est pas vide et absent du catalogue, l'ajoute (sans journal)."""
    nom_propre = " ".join(str(nom).strip().split())
    if not nom_propre:
        return
    assurer_catalogue(conn)
    cle = _cle_unique(nom_propre)
    for ligne in conn.execute("SELECT nom FROM formes"):
        if _cle_unique(ligne["nom"]) == cle:
            return
    try:
        conn.execute("INSERT INTO formes (nom) VALUES (?)", (nom_propre,))
    except sqlite3.IntegrityError:
        pass
