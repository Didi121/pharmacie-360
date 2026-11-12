"""Route d'activation d'une officine (SA-09).

`POST /api/activation` est la seule route de la console qui n'exige pas de
signature d'officine : elle est protégée par TLS, par la clé de licence et par
une limite de cinq échecs par adresse en quinze minutes.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import activation, limites
from ..dependances import obtenir_connexion

routeur = APIRouter(prefix="/api", tags=["activation"])

MESSAGE_LIMITE = "Trop de tentatives. Réessayez dans quelques minutes."


class DemandeActivation(BaseModel):
    """Corps d'activation : licence, clé publique Ed25519 et identité."""

    cle_licence: str = Field(min_length=1, max_length=128)
    cle_publique: str = Field(min_length=1, max_length=256)
    id_public: str = Field(min_length=1, max_length=64)
    nom: str = Field(min_length=1, max_length=128)
    ville: str = Field(default="", max_length=128)


def _adresse(request: Request) -> str:
    return request.client.host if request.client else "inconnue"


@routeur.post("/activation")
def activer(
    demande: DemandeActivation,
    request: Request,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> dict:
    """Active une licence et épingle la clé publique de l'officine."""
    adresse = _adresse(request)
    if limites.trop_de_tentatives(adresse):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=MESSAGE_LIMITE,
        )

    try:
        resultat = activation.activer(
            conn,
            cle_licence=demande.cle_licence,
            cle_publique=demande.cle_publique,
            id_public=demande.id_public,
            nom=demande.nom,
            ville=demande.ville,
        )
    except activation.ErreurActivation as exc:
        if exc.statut_http in (401, 409):
            limites.enregistrer_echec(adresse)
        raise HTTPException(
            status_code=exc.statut_http, detail=str(exc)
        ) from exc

    limites.reinitialiser(adresse)
    return resultat
