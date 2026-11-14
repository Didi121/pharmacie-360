"""Maintenance à distance via jeton pharmacien (SA-17)."""
from __future__ import annotations

import sqlite3

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from .. import config, maintenance_console, parc
from ..dependances import obtenir_connexion
from .auth import operateur_courant

routeur = APIRouter(prefix="/api/officines", tags=["maintenance"])


@routeur.get("/{id_public}/maintenance/sante")
def sante_via_maintenance(
    id_public: str,
    operateur: dict = Depends(operateur_courant),
    conn: sqlite3.Connection = Depends(obtenir_connexion),
):
    """Santé détaillée de l'officine tant qu'un accès maintenance est ouvert."""
    _ = operateur
    officine = parc.obtenir_officine(conn, id_public)
    if officine is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Officine inconnue.")
    jeton = maintenance_console.jeton_actif(conn, int(officine["id"]))
    if jeton is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Aucun accès maintenance ouvert pour cette officine.",
        )
    base = config.URL_OFFICINE_CALLBACK.rstrip("/")
    if not base:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CONSOLE_URL_OFFICINE non configurée.",
        )
    try:
        reponse = httpx.get(
            f"{base}/api/maintenance/sante",
            headers={"Authorization": f"Maintenance {jeton}"},
            timeout=10.0,
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Officine injoignable.",
        ) from exc
    if reponse.status_code != 200:
        raise HTTPException(
            status_code=reponse.status_code,
            detail=reponse.text or "Lecture refusée par l'officine.",
        )
    return reponse.json()