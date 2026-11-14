"""Routes des partenaires : fournisseurs et clients."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import partenaires

routeur = APIRouter(prefix="/api", tags=["partenaires"])


@routeur.get("/fournisseurs")
def lister_fournisseurs(
    _utilisateur: dict = Depends(dependances.exiger_un_module(
        "fournisseurs", "entrees", "produits", "commandes",
    )),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Fiches fournisseurs (téléphone, e-mail, IFU).

    Réservé aux écrans qui en ont besoin : fournisseurs, entrées, produits,
    commandes. Un compte de caisse seule ne les lit plus.
    """
    return partenaires.lister_fournisseurs(conn)


@routeur.post("/fournisseurs", status_code=status.HTTP_201_CREATED)
def ajouter_fournisseur(
    demande: schemas.DemandeFournisseur,
    autorise: dict = Depends(dependances.exiger_permission("ajouter_fournisseur")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        identifiant = partenaires.ajouter_fournisseur(
            conn, demande.nom, demande.telephone, demande.email,
            ifu_actif=demande.ifu_actif,
            utilisateur_id=autorise["id"],
        )
    except partenaires.ErreurPartenaire as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"id": identifiant}


@routeur.put("/fournisseurs/{fournisseur_id}")
def modifier_fournisseur(
    fournisseur_id: int,
    demande: schemas.DemandeModificationFournisseur,
    autorise: dict = Depends(dependances.exiger_permission("modifier_fournisseur")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    champs = {
        champ: valeur
        for champ, valeur in demande.model_dump(exclude_unset=True).items()
        if valeur is not None
    }
    try:
        return partenaires.modifier_fournisseur(
            conn, fournisseur_id, utilisateur_id=autorise["id"], **champs
        )
    except partenaires.ErreurPartenaire as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.delete("/fournisseurs/{fournisseur_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer_fournisseur(
    fournisseur_id: int,
    autorise: dict = Depends(dependances.exiger_permission("supprimer_fournisseur")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        partenaires.supprimer_fournisseur(
            conn, fournisseur_id, utilisateur_id=autorise["id"]
        )
    except partenaires.ErreurPartenaire as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.get("/clients")
def lister_clients(
    _autorise: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    return partenaires.lister_clients(conn)


@routeur.delete("/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer_client(
    client_id: int,
    autorise: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        partenaires.supprimer_client(
            conn, client_id, utilisateur_id=autorise["id"]
        )
    except partenaires.ErreurPartenaire as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
