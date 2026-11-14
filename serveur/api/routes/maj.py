"""Routes de mise à jour manuelle (SA-14).

Le bouton « Installer maintenant » du pharmacien déclenche la même séquence
que l'installation automatique à la fermeture : sauvegarde, extraction,
migrations, basculement, santé, retour arrière en cas d'échec.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import dependances
from ...core import mise_a_jour

routeur = APIRouter(prefix="/api/maj", tags=["mise à jour"])


class DemandeInstallation(BaseModel):
    version: str = Field(min_length=1, max_length=64)


@routeur.post("/installer")
def installer_maintenant(
    demande: DemandeInstallation,
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Déclenche l'installation d'un paquet maintenant (forcer = True)."""
    try:
        return mise_a_jour.installer(demande.version, forcer=True)
    except mise_a_jour.SignatureInvalide as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except mise_a_jour.ErreurMiseAJour as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
