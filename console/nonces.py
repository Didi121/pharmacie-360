"""Nonces anti-rejeu de la console (SA-08).

Un nonce est mémorisé par officine. Il est oublié après 24 heures : au-delà,
l'horodatage de la requête est de toute façon hors de la fenêtre de 5 minutes.
Les fonctions de ce module ne valident pas la transaction ; l'appelant décide
du moment du commit.
"""
from __future__ import annotations

import sqlite3

from .signature import DUREE_NONCE_S


def purger(conn: sqlite3.Connection, maintenant: int) -> int:
    """Supprime les nonces vus il y a plus de 24 heures."""
    curseur = conn.execute(
        "DELETE FROM nonces WHERE vu_le <= ?",
        (int(maintenant) - DUREE_NONCE_S,),
    )
    return int(curseur.rowcount)


def enregistrer(
    conn: sqlite3.Connection,
    officine_id: int,
    nonce: str,
    vu_le: int,
) -> bool:
    """Mémorise un nonce ; renvoie False s'il a déjà été vu pour l'officine."""
    try:
        conn.execute(
            "INSERT INTO nonces (officine_id, nonce, vu_le) VALUES (?, ?, ?)",
            (int(officine_id), str(nonce), int(vu_le)),
        )
    except sqlite3.IntegrityError:
        return False
    return True
