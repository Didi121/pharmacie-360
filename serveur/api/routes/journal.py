"""Route du journal d'audit : qui a fait quoi, quand."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from .. import dependances
from ...core import securite

routeur = APIRouter(prefix="/api", tags=["journal"])


@routeur.get("/journal")
def journal(
    _autorise: dict = Depends(dependances.exiger_module("journal")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les dernières entrées d'audit (réservé aux pharmaciens)."""
    return securite.lister_journal(conn)
