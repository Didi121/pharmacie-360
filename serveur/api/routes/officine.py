"""Routes de l'identité locale de l'officine (SA-01)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import licence, officine, sante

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


def _licence_absente() -> dict:
    """Réponse de lecture tant qu'aucune clé de licence n'a été saisie."""
    return {
        "id": 1,
        "empreinte": "",
        "apercu": "",
        "formule": "",
        "expire_le": "",
        "statut": "absente",
        "verifiee_le": "",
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


@routeur.get("/officine/licence")
def lire_licence(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """La licence locale (statut `absente` avant la première clé)."""
    return licence.lire_licence(conn) or _licence_absente()


@routeur.post("/officine/licence")
def enregistrer_licence(
    demande: schemas.DemandeLicence,
    autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Vérifie la clé et n'en garde que l'empreinte et l'aperçu.

    Aucun appel réseau, aucun blocage de vente : le statut reste `en_attente`
    jusqu'à ce que la console (phase B) réponde.
    """
    try:
        return licence.enregistrer_licence(
            conn, demande.cle, utilisateur_id=autorise["id"]
        )
    except licence.OfficineAbsente as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except licence.ErreurLicence as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc


@routeur.get("/officine/sante")
def lire_sante(
    _autorise: dict = Depends(dependances.exiger_permission("gerer_acces")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Mesure et enregistre un instantané technique (aucun appel réseau).

    La route publique `GET /api/sante` reste inchangée : ces mesures détaillées
    ne sont visibles qu'avec la permission `gerer_acces`.
    """
    return sante.enregistrer_instantane(conn)
