"""Routes des ventes : enregistrement, historique, statistiques."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import ventes

routeur = APIRouter(prefix="/api", tags=["ventes"])


@routeur.post("/ventes", status_code=status.HTTP_201_CREATED)
def enregistrer(
    demande: schemas.DemandeVente,
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Enregistre une vente (tout utilisateur connecté, pharmacien ou vendeur)."""
    lignes = [ligne.model_dump() for ligne in demande.lignes]
    try:
        return ventes.enregistrer_vente(conn, lignes, utilisateur_id=utilisateur["id"])
    except ventes.ErreurVente as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.get("/ventes")
def historique(
    _pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """L'historique des ventes (réservé aux pharmaciens)."""
    return ventes.lister_ventes(conn)


@routeur.get("/stats")
def stats(
    _pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les chiffres du tableau de bord (réservé aux pharmaciens)."""
    return ventes.statistiques(conn)
