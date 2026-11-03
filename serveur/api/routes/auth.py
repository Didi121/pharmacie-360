"""Routes d'authentification : connexion, comptes, mots de passe.

La connexion est protégée contre la force brute : trop d'échecs (par compte et
par adresse) → 429 pendant la fenêtre (voir config.py).
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, status

from .. import dependances, schemas
from ...core import securite

routeur = APIRouter(prefix="/api/auth", tags=["authentification"])


@routeur.post("/connexion", response_model=schemas.ReponseConnexion)
def connexion(
    demande: schemas.DemandeConnexion,
    requete: Request,
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Vérifie les identifiants et délivre un jeton valable 12 heures."""
    cle = f"{demande.nom_utilisateur.strip().lower()}|{requete.client.host}"
    if securite.trop_de_tentatives(cle):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives. Réessayez dans quelques minutes.",
        )
    try:
        utilisateur = securite.authentifier(
            conn, demande.nom_utilisateur, demande.mot_de_passe
        )
    except securite.ErreurAuthentification as exc:
        securite.enregistrer_echec_connexion(cle)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc
    securite.reinitialiser_echecs_connexion(cle)
    jeton = securite.creer_jeton(utilisateur["id"], utilisateur["role"])
    droits = securite.droits_utilisateur(conn, utilisateur["id"]) or {"peut_encaisser": True}
    securite.journaliser(
        conn, utilisateur["id"], "connexion",
        f"Connexion de {utilisateur['nom_utilisateur']}",
    )
    return schemas.ReponseConnexion(
        jeton=jeton,
        nom_utilisateur=utilisateur["nom_utilisateur"],
        role=utilisateur["role"],
        peut_encaisser=droits["peut_encaisser"],
    )


@routeur.get("/comptes")
def lister_comptes(
    _pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """La liste des comptes (sans jamais exposer les mots de passe)."""
    return securite.lister_utilisateurs(conn)


@routeur.post("/comptes", status_code=status.HTTP_201_CREATED)
def creer_compte(
    demande: schemas.DemandeCompte,
    pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Crée un compte utilisateur (réservé aux pharmaciens)."""
    try:
        identifiant = securite.creer_utilisateur(
            conn, demande.nom_utilisateur, demande.mot_de_passe, demande.role,
            peut_encaisser=demande.peut_encaisser,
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
        "peut_encaisser": demande.peut_encaisser,
    }


@routeur.post("/comptes/{utilisateur_id}/encaissement")
def basculer_encaissement(
    utilisateur_id: int,
    demande: schemas.DemandeAutorisationEncaissement,
    pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Autorise ou interdit l'encaissement à un compte (réservé aux pharmaciens)."""
    try:
        return securite.basculer_encaissement(
            conn, utilisateur_id, demande.autorise,
            par_utilisateur_id=pharmacien_courant["id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/mot_de_passe")
def changer_mon_mot_de_passe(
    demande: schemas.DemandeMotDePasse,
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Chaque utilisateur change SON mot de passe (l'actuel est exigé)."""
    try:
        securite.changer_mot_de_passe(
            conn, utilisateur["id"],
            demande.mot_de_passe_actuel, demande.nouveau_mot_de_passe,
        )
    except securite.ErreurAuthentification as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"etat": "ok"}


@routeur.post("/comptes/{utilisateur_id}/mot_de_passe")
def reinitialiser_mot_de_passe(
    utilisateur_id: int,
    demande: schemas.DemandeReinitialisation,
    pharmacien_courant: dict = Depends(dependances.pharmacien),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Réinitialise le mot de passe d'un compte (réservé aux pharmaciens)."""
    try:
        securite.reinitialiser_mot_de_passe(
            conn, utilisateur_id, demande.nouveau_mot_de_passe,
            par_utilisateur_id=pharmacien_courant["id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"etat": "ok"}
