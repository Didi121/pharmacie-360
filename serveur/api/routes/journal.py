"""Route du journal d'audit : qui a fait quoi, quand (filtrable)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from .. import dependances
from ...core import securite

routeur = APIRouter(prefix="/api", tags=["journal"])


@routeur.get("/journal")
def journal(
    auteur: str = "",
    action: str = "",
    _autorise: dict = Depends(dependances.exiger_module("journal")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les entrées d'audit, filtrables par auteur et par action (réservé aux habilités)."""
    return securite.lister_journal(conn, auteur=auteur, action=action)
