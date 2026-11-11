"""Dépendances FastAPI : connexion à la base, identification, contrôle des rôles.

Une « dépendance » est un mécanisme FastAPI : elle prépare ce dont une route a
besoin (connexion, utilisateur courant) et peut refuser la requête (401/403).
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..core import acces_maintenance, base_donnees, securite

# Extrait le jeton de l'en-tête « Authorization: Bearer … ».
# auto_error=False : on rédige nous-mêmes le message quand le jeton est absent.
securite_http = HTTPBearer(auto_error=False)


def obtenir_connexion() -> Iterator[sqlite3.Connection]:
    """Ouvre une connexion à la base par requête, fermée automatiquement à la fin."""
    conn = base_donnees.connexion()
    try:
        yield conn
    finally:
        conn.close()


def _entete_authorization(request: Request) -> str:
    return request.headers.get("Authorization", "")


def utilisateur_courant(
    request: Request,
    identifiants: HTTPAuthorizationCredentials | None = Depends(securite_http),
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> dict:
    """Les droits courants ({id, nom_utilisateur, role, jti, …}) si la session est
    valide, sinon 401.

    À CHAQUE requête : (1) le jeton est vérifié (signature, expiration), (2) sa
    ligne `sessions` est contrôlée par le serveur — inconnue, révoquée, expirée
    ou inactive → 401 — et `derniere_activite` est rafraîchie, (3) les droits
    sont relus en base (un changement de rôle ou de modules est immédiat, et la
    session est révoquée si le compte n'existe plus ou est désactivé).
    """
    entete = _entete_authorization(request)
    if entete.lower().startswith("maintenance "):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Jeton de maintenance non utilisable sur cette route.",
        )
    if identifiants is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Connexion requise."
        )
    try:
        contenu = securite.decoder_jeton(identifiants.credentials)
        securite.valider_session(conn, contenu["jti"])
    except securite.ErreurAuthentification as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc
    droits = securite.droits_utilisateur(conn, contenu["id"])
    if droits is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session révoquée : le compte n'existe plus.",
        )
    return {"id": contenu["id"], "jti": contenu["jti"], **droits}


def exiger_role(role_requis: str):
    """Fabrique une dépendance qui refuse (403) si le rôle ne correspond pas."""

    def _verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        if utilisateur["role"] != role_requis:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Cette action est réservée aux {role_requis}s.",
            )
        return utilisateur

    return _verifier


def exiger_permission(permission: str):
    """Fabrique une dépendance : l'opération exige la permission.

    La liste s'applique à TOUS les rôles : un pharmacien n'a la permission que
    si elle figure dans ses permissions résolues (préréglage du rôle par défaut,
    ou liste explicite définie par l'administrateur).
    """

    def _verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        if permission in utilisateur.get("permissions", []):
            return utilisateur
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Opération non autorisée pour ce compte (permission « {permission} » manquante).",
        )

    return _verifier


def exiger_un_module(*modules: str):
    """Fabrique une dépendance : au moins un des modules doit être accordé.

    Sert aux lectures partagées par plusieurs écrans (alertes : stock ou
    tableau ; liste des fournisseurs : fiche, entrées, produits ou commandes).
    Sans cela, un compte dont on a retiré ces menus lisait quand même les
    données par l'API.
    """

    def _verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        possedes = set(utilisateur.get("modules", []))
        if possedes.intersection(modules):
            return utilisateur
        attendus = ", ".join(f"« {module} »" for module in modules)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Aucun de ces modules n'est accordé à ce compte : {attendus}.",
        )

    return _verifier


def exiger_module(module: str):
    """Fabrique une dépendance : la lecture exige le module.

    La liste s'applique à TOUS les rôles : un pharmacien n'a le module que s'il
    figure dans ses modules résolus (préréglage du rôle par défaut, ou liste
    explicite définie par l'administrateur).
    """

    def _verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        if module in utilisateur.get("modules", []):
            return utilisateur
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Module « {module} » non accordé à ce compte.",
        )

    return _verifier


def exiger_jeton_maintenance(
    request: Request,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> dict:
    """Accès réservé au schéma « Authorization: Maintenance … » (pas le JWT caissier)."""
    entete = _entete_authorization(request)
    if not entete.lower().startswith("maintenance "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de maintenance requis.",
        )
    jeton = entete.split(" ", 1)[1].strip()
    try:
        return acces_maintenance.valider_jeton(conn, jeton)
    except acces_maintenance.JetonMaintenanceInvalide as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc


# Raccourcis utilisés par les routes.
pharmacien = exiger_role("pharmacien")
