"""Routes d'authentification de la console (SA-06)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .. import base_donnees, securite

routeur = APIRouter(prefix="/api/auth", tags=["authentification"])
jeton_bearer = HTTPBearer(auto_error=False)

MESSAGE_401 = "Nom d'utilisateur ou mot de passe incorrect."
MESSAGE_JETON = "Jeton absent, invalide ou expiré."


class DemandeConnexion(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=128)


def obtenir_connexion():
    conn = base_donnees.connexion()
    try:
        yield conn
    finally:
        conn.close()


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
