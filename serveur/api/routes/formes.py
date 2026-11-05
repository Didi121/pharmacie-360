"""Routes du catalogue de formes galéniques."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import dependances
from ...core import formes

routeur = APIRouter(prefix="/api", tags=["formes"])


class DemandeForme(BaseModel):
    nom: str = Field(min_length=1, max_length=100)


@routeur.get("/formes")
def lister(
    _utilisateur: dict = Depends(dependances.exiger_module("produits")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Liste triée des formes — module « produits » requis."""
    return formes.lister_formes(conn)


@routeur.post("/formes", status_code=status.HTTP_201_CREATED)
def creer(
    demande: DemandeForme,
    autorise: dict = Depends(dependances.exiger_permission("ajouter_produit")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Ajoute une forme au catalogue (permission « ajouter_produit »)."""
    try:
        return formes.ajouter_forme(
            conn, demande.nom, utilisateur_id=autorise["id"]
        )
    except formes.ErreurForme as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
