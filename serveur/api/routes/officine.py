"""Routes de l'identité locale de l'officine (SA-01)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import officine

routeur = APIRouter(prefix="/api", tags=["officine"])


def _identite_vide() -> dict:
    """Réponse de lecture tant que l'officine n'a pas encore été enregistrée."""
    return {
        "id": 1,
        "id_public": None,
        "nom": "",
        "ville": "",
        "pays": officine.PAYS_DEFAUT,
        "cree_le": None,
        "modifie_le": None,
    }


@routeur.get("/officine")
def lire_officine(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """L'identité enregistrée (champs vides avant le premier enregistrement)."""
    return officine.lire_officine(conn) or _identite_vide()


@routeur.put("/officine")
def enregistrer_officine(
    demande: schemas.DemandeOfficine,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Crée l'officine ou corrige son nom / sa ville / son pays.

    L'identifiant public reste stable ; l'opération est journalisée.
    """
    try:
        return officine.enregistrer_officine(
            conn,
            nom=demande.nom,
            ville=demande.ville,
            pays=demande.pays,
            utilisateur_id=autorise["id"],
        )
    except officine.ErreurOfficine as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
