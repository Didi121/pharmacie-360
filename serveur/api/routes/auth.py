"""Routes d'authentification : connexion et création de comptes."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import securite

routeur = APIRouter(prefix="/api/auth", tags=["authentification"])


@routeur.post("/connexion", response_model=schemas.ReponseConnexion)
def connexion(
    demande: schemas.DemandeConnexion,
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Vérifie les identifiants et délivre un jeton valable 12 heures."""
    try:
        utilisateur = securite.authentifier(
            conn, demande.nom_utilisateur, demande.mot_de_passe
        )
    except securite.ErreurAuthentification as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc
    jeton = securite.creer_jeton(utilisateur["id"], utilisateur["role"])
    securite.journaliser(
        conn, utilisateur["id"], "connexion",
        f"Connexion de {utilisateur['nom_utilisateur']}",
    )
    return schemas.ReponseConnexion(
        jeton=jeton,
        nom_utilisateur=utilisateur["nom_utilisateur"],
        role=utilisateur["role"],
    )


@routeur.post("/comptes", status_code=status.HTTP_201_CREATED)
def creer_compte(
    demande: schemas.DemandeCompte,
    pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Crée un compte utilisateur (réservé aux pharmaciens)."""
    try:
        identifiant = securite.creer_utilisateur(
            conn, demande.nom_utilisateur, demande.mot_de_passe, demande.role
        )
    except securite.NomUtilisateurDejaPris as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    securite.journaliser(
        conn, pharmacien_courant["id"], "creation_compte",
        f"Création du compte {demande.nom_utilisateur.strip().lower()} (rôle {demande.role})",
    )
    return {
        "id": identifiant,
        "nom_utilisateur": demande.nom_utilisateur.strip().lower(),
        "role": demande.role,
    }
