"""Routes d'accès maintenance temporaire (SA-16)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, status

from .. import dependances, schemas
from ...core import acces_maintenance, file_remontee, sauvegardes, securite

routeur = APIRouter(prefix="/api/maintenance", tags=["maintenance"])


@routeur.post("/acces")
def ouvrir_acces_maintenance(
    demande: schemas.DemandeOuvertureMaintenance,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Ouvre un accès maintenance : le jeton est renvoyé une seule fois."""
    try:
        ligne, jeton = acces_maintenance.ouvrir_acces(
            conn,
            motif=demande.motif,
            duree_minutes=demande.duree_minutes,
            utilisateur_id=autorise["id"],
        )
    except acces_maintenance.ErreurAccesMaintenance as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {**ligne, "jeton": jeton}


@routeur.post("/acces/fermer")
def fermer_acces_maintenance(
    demande: schemas.DemandeFermetureMaintenance,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Referme l'accès maintenance (le plus récent si l'identifiant est absent)."""
    try:
        ligne = acces_maintenance.fermer_acces(
            conn,
            utilisateur_id=autorise["id"],
            acces_id=demande.id,
        )
    except acces_maintenance.ErreurAccesMaintenance as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    if ligne is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucun accès maintenance ouvert à fermer.",
        )
    return ligne


@routeur.get("/sante")
def sante_maintenance(
    _acces: dict = Depends(dependances.exiger_jeton_maintenance),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Instantané technique détaillé (jeton de maintenance uniquement)."""
    return acces_maintenance.instantane_maintenance(conn)


@routeur.get("/journal")
def journal_maintenance(
    limite: int = Query(200, ge=1, le=1000),
    decalage: int = Query(0, ge=0),
    _acces: dict = Depends(dependances.exiger_jeton_maintenance),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Journal d'audit filtré par la liste blanche technique."""
    lignes = securite.lister_journal(conn, limite=limite, decalage=decalage)
    autorisees = set(file_remontee.LISTE_BLANCHE_AUDIT)
    return [ligne for ligne in lignes if ligne["action"] in autorisees]


@routeur.post("/sauvegarde")
def declencher_sauvegarde(
    _acces: dict = Depends(dependances.exiger_jeton_maintenance),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Copie la base et la trace (jeton de maintenance uniquement)."""
    try:
        return sauvegardes.declencher_sauvegarde_locale(conn)
    except sauvegardes.ErreurSauvegarde as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc
