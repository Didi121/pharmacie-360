"""Routes des commandes fournisseurs : préparation, suggestions, envoi, réception."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import commandes

routeur = APIRouter(prefix="/api", tags=["commandes"])


@routeur.get("/suggestions")
def suggestions(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """La suggestion de commande (fin de journée) : produits à réapprovisionner."""
    return commandes.suggestions(conn)


@routeur.get("/commandes")
def lister(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    return commandes.lister_commandes(conn)


@routeur.get("/commandes/{commande_id}")
def detail(
    commande_id: int,
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return commandes.obtenir_commande(conn, commande_id)
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@routeur.post("/commandes", status_code=status.HTTP_201_CREATED)
def creer(
    demande: schemas.DemandeCommande,
    autorise: dict = Depends(dependances.exiger_permission("creer_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return commandes.creer_commande(
            conn, demande.fournisseur_id,
            [ligne.model_dump() for ligne in demande.lignes],
            utilisateur_id=autorise["id"],
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/commandes/{commande_id}/statut")
def changer_statut(
    commande_id: int,
    demande: schemas.DemandeStatutCommande,
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Fait avancer une commande : l'envoi et la réception sont deux permissions distinctes."""
    permission = "envoyer_commande" if demande.statut == "envoyee" else "recevoir_commande"
    if utilisateur["role"] != "pharmacien" and permission not in utilisateur.get("permissions", []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Opération non autorisée pour ce compte (permission « {permission} » manquante).",
        )
    try:
        return commandes.changer_statut(
            conn, commande_id, demande.statut,
            utilisateur_id=utilisateur["id"],
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.delete("/commandes/{commande_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer(
    commande_id: int,
    autorise: dict = Depends(dependances.exiger_permission("creer_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        commandes.supprimer_commande(
            conn, commande_id, utilisateur_id=autorise["id"]
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
