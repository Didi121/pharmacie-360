"""Route du registre des produits contrôlés : consultation en lecture seule.

Réservée aux comptes qui ont la permission « gerer_produits_controles »
(403 sinon). Aucune route ne modifie ni n'efface une ligne : le registre est
append-only, côté application comme côté base (triggers SQLite).
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

from .. import dependances
from ...core import registre

routeur = APIRouter(prefix="/api", tags=["registre"])


@routeur.get("/registre-controles")
def consulter(
    limite: int = Query(200, ge=1, le=1000),
    decalage: int = Query(0, ge=0),
    _autorise: dict = Depends(dependances.exiger_permission("gerer_produits_controles")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Le registre officiel : dispensations et retours, la plus récente en premier.

    Lecture seule sous la permission « gerer_produits_controles » (un
    caissier, même avec le module caisse, n'y accède pas). Pagination :
    `limite` (1 à 1000, défaut 200) et `decalage` (défaut 0).
    """
    return registre.lister_registre(conn, limite=limite, decalage=decalage)
