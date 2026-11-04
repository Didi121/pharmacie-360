"""Route du journal d'audit : qui a fait quoi, quand (filtrable et paginé)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

from .. import dependances
from ...core import securite

routeur = APIRouter(prefix="/api", tags=["journal"])


@routeur.get("/journal")
def journal(
    auteur: str = "",
    action: str = "",
    limite: int = Query(200, ge=1, le=1000),
    decalage: int = Query(0, ge=0),
    _autorise: dict = Depends(dependances.exiger_module("journal")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les entrées d'audit, filtrables par auteur et par action (réservé aux habilités).

    Pagination : `limite` (1 à 1000, défaut 200) et `decalage` (défaut 0)
    permettent de remonter au-delà des 200 entrées les plus récentes.
    """
    return securite.lister_journal(
        conn, auteur=auteur, action=action, limite=limite, decalage=decalage
    )
