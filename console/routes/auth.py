"""Routes d'authentification de la console (SA-06)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .. import securite
from ..dependances import obtenir_connexion

routeur = APIRouter(prefix="/api/auth", tags=["authentification"])
jeton_bearer = HTTPBearer(auto_error=False)

MESSAGE_401 = "Nom d'utilisateur ou mot de passe incorrect."
MESSAGE_JETON = "Jeton absent, invalide ou expiré."


class DemandeConnexion(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=128)


class DemandeCreationOperateur(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=128)


def operateur_courant(
    identifiants: HTTPAuthorizationCredentials | None = Depends(jeton_bearer),
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> dict:
    """L'opérateur actif désigné par le jeton Bearer."""
    if identifiants is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_JETON,
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        charge = securite.decoder_jeton(identifiants.credentials)
    except securite.ErreurJeton as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_JETON,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    ligne = conn.execute(
        "SELECT id, nom_utilisateur, actif FROM operateurs WHERE id = ?",
        (int(charge["sub"]),),
    ).fetchone()
    if ligne is None or not ligne["actif"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_JETON,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "id": int(ligne["id"]),
        "nom_utilisateur": ligne["nom_utilisateur"],
    }


@routeur.post("/connexion")
def connexion(
    demande: DemandeConnexion,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
):
    """Connexion d'un opérateur : renvoie un jeton ou un 401 uniforme."""
    try:
        operateur = securite.authentifier(
            conn, demande.nom_utilisateur, demande.mot_de_passe
        )
    except securite.ErreurAuthentification as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return {
        "jeton": securite.creer_jeton(operateur),
        "nom_utilisateur": operateur["nom_utilisateur"],
    }


@routeur.get("/moi")
def moi(operateur: dict = Depends(operateur_courant)):
    """Vérifie le jeton et renvoie l'opérateur connecté."""
    return operateur


@routeur.post("/operateurs")
def creer_operateur_route(
    demande: DemandeCreationOperateur,
    operateur: dict = Depends(operateur_courant),
    conn: sqlite3.Connection = Depends(obtenir_connexion),
):
    """Crée un second opérateur (réservé à un opérateur déjà connecté)."""
    try:
        identifiant = securite.creer_operateur_journalise(
            conn,
            demande.nom_utilisateur,
            demande.mot_de_passe,
            par_operateur=operateur["nom_utilisateur"],
        )
    except securite.NomDejaPris as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    nom = demande.nom_utilisateur.strip().lower()
    return {"id": identifiant, "nom_utilisateur": nom, "actif": True}


@routeur.post("/operateurs/{operateur_id}/desactivation")
def desactiver_operateur_route(
    operateur_id: int,
    operateur: dict = Depends(operateur_courant),
    conn: sqlite3.Connection = Depends(obtenir_connexion),
):
    """Désactive un opérateur (impossible pour le dernier actif)."""
    try:
        return securite.desactiver_operateur(
            conn,
            operateur_id,
            par_operateur=operateur["nom_utilisateur"],
        )
    except securite.DernierOperateurActif as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
