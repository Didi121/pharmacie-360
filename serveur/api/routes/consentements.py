"""Consentements explicites du pharmacien (SA-18)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import consentements as coeur_consentements

routeur = APIRouter(prefix="/api/consentements", tags=["consentements"])


@routeur.post("/accorder")
def accorder_consentement(
    demande: schemas.DemandeConsentement,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return coeur_consentements.accorder(
            conn,
            categorie=demande.categorie,
            duree_jours=demande.duree_jours,
            utilisateur_id=autorise["id"],
        )
    except coeur_consentements.ErreurConsentement as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@routeur.post("/revoquer")
def revoquer_consentement(
    demande: schemas.DemandeRevocationConsentement,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return coeur_consentements.revoquer(
            conn,
            categorie=demande.categorie,
            utilisateur_id=autorise["id"],
        )
    except coeur_consentements.ErreurConsentement as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@routeur.get("")
def lister_consentements(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    return coeur_consentements.lister(conn)