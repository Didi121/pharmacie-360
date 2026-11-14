"""Routes d'authentification : connexion, comptes, mots de passe.

La connexion est protégée contre la force brute : trop d'échecs (par compte et
par adresse) → 429 pendant la fenêtre (voir config.py).
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, status

from .. import dependances, schemas
from ...core import licence, securite

routeur = APIRouter(prefix="/api/auth", tags=["authentification"])


def hote_client(requete: Request) -> str:
    """L'adresse du client pour le compteur anti force-brute.

    Certaines requêtes ASGI n'ont pas de client (``requete.client`` vaut
    None) : on ne plante pas, on groupe ces tentatives sous « inconnu ».
    """
    client = requete.client
    if client is None or not client.host:
        return "inconnu"
    return client.host


@routeur.post("/connexion", response_model=schemas.ReponseConnexion)
def connexion(
    demande: schemas.DemandeConnexion,
    requete: Request,
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Vérifie les identifiants et délivre un jeton valable 12 heures."""
    cle = f"{demande.nom_utilisateur.strip().lower()}|{hote_client(requete)}"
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
    jeton, jti = securite.creer_jeton(utilisateur["id"], utilisateur["role"])
    # La connexion clôt les sessions déjà expirées du compte (ménage), puis
    # ouvre LA ligne `sessions` de ce jeton : à partir d'ici, le serveur peut
    # le révoquer et contrôler son inactivité.
    securite.revoquer_sessions_expirees(conn, utilisateur["id"])
    securite.ouvrir_session(conn, utilisateur["id"], jti)
    modules = securite.modules_utilisateur(conn, utilisateur["id"])
    permissions = securite.permissions_utilisateur(conn, utilisateur["id"])
    securite.journaliser(
        conn, utilisateur["id"], "connexion",
        f"Connexion de {utilisateur['nom_utilisateur']}",
    )
    return schemas.ReponseConnexion(
        jeton=jeton,
        nom_utilisateur=utilisateur["nom_utilisateur"],
        role=utilisateur["role"],
        modules=modules,
        permissions=permissions,
        licence=licence.avertissement_licence(conn),
    )


@routeur.post("/deconnexion")
def deconnexion(
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Révoque la session courante : le jeton cesse de fonctionner, même copié.

    C'est le pendant serveur du bouton « sortie » du client web : le navigateur
    oublie le jeton, et le serveur marque la ligne `sessions` comme révoquée.
    """
    securite.revoquer_session(conn, utilisateur["jti"])
    securite.journaliser(
        conn, utilisateur["id"], "deconnexion",
        f"Déconnexion de « {utilisateur['nom_utilisateur']} »",
    )
    return {"etat": "ok"}


@routeur.get("/connectes")
def lister_connectes(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Qui est connecté en ce moment (sessions actives, dernière activité).

    Réservé à la gestion des accès : un pharmacien (ou tout compte avec
    « gerer_acces ») voit qui travaille sur le poste.
    """
    return securite.lister_sessions_actives(conn)


@routeur.get("/comptes")
def lister_comptes(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """La liste des comptes (sans jamais exposer les mots de passe) — gestion des accès."""
    return securite.lister_utilisateurs(conn)


@routeur.post("/comptes", status_code=status.HTTP_201_CREATED)
def creer_compte(
    demande: schemas.DemandeCompte,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Crée un compte utilisateur (permission « gerer_acces »)."""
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
        conn, autorise["id"], "creation_compte",
        f"Création du compte {demande.nom_utilisateur.strip().lower()} (rôle {demande.role})",
    )
    return {
        "id": identifiant,
        "nom_utilisateur": demande.nom_utilisateur.strip().lower(),
        "role": demande.role,
        "modules": securite.modules_utilisateur(conn, identifiant),
    }


@routeur.post("/comptes/{utilisateur_id}/activation")
def basculer_activation(
    utilisateur_id: int,
    demande: schemas.DemandeActivation,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Active ou désactive un compte (désactiver révoque ses sessions)."""
    try:
        return securite.basculer_activation(
            conn, utilisateur_id, demande.actif,
            par_utilisateur_id=autorise["id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/comptes/{utilisateur_id}/modules")
def definir_modules(
    utilisateur_id: int,
    demande: schemas.DemandeModules,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Définit la liste des modules d'un compte (permission « gerer_acces »).

    La liste enregistrée est explicite et remplace le préréglage du rôle pour
    TOUS les rôles : une liste vide signifie « aucun module ».
    """
    try:
        return securite.definir_modules(
            conn, utilisateur_id, demande.modules,
            par_utilisateur_id=autorise["id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/comptes/{utilisateur_id}/permissions")
def definir_permissions(
    utilisateur_id: int,
    demande: schemas.DemandePermissions,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Définit la liste des opérations autorisées à un compte (permission « gerer_acces »).

    La liste enregistrée est explicite et remplace le préréglage du rôle pour
    TOUS les rôles : une liste vide signifie « aucune opération ».
    """
    try:
        return securite.definir_permissions(
            conn, utilisateur_id, demande.permissions,
            par_utilisateur_id=autorise["id"],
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
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Réinitialise le mot de passe d'un compte (permission « gerer_acces »)."""
    try:
        securite.reinitialiser_mot_de_passe(
            conn, utilisateur_id, demande.nouveau_mot_de_passe,
            par_utilisateur_id=autorise["id"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"etat": "ok"}
