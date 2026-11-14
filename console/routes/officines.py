"""Écran Super admin : parc d'officines et dernières remontées (SA-12).

Les routes renvoient uniquement des données techniques : identité, statut de
licence, dates des dernières remontées sante/sauvegarde et nombre de copies
d'audit. Aucun prix, aucun client, aucun patient, aucun registre.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import base_donnees, parc
from ..dependances import obtenir_connexion
from .auth import operateur_courant

routeur = APIRouter(prefix="/api/officines", tags=["officines"])


class DemandeMotif(BaseModel):
    """Motif obligatoire d'une suspension ou d'un rétablissement."""

    motif: str = Field(default="", max_length=500)


@routeur.get("")
def lister_officines(
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    _operateur: dict = Depends(operateur_courant),
) -> list[dict]:
    """Vue d'ensemble du parc d'officines."""
    return parc.resume_officines(conn)


@routeur.get("/{id_public}")
def detail_officine(
    id_public: str,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    _operateur: dict = Depends(operateur_courant),
) -> dict:
    """Détail d'une officine avec ses copies de journal."""
    officine = parc.obtenir_officine(conn, id_public)
    if officine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Officine inconnue.",
        )
    resume = parc.resume_officines(conn)
    fiche = next(
        (item for item in resume if item["id_public"] == id_public), None
    )
    assert fiche is not None

    copies = conn.execute(
        "SELECT journal_id, auteur, action, details, recu_le "
        "FROM copies_journal WHERE officine_id = ? ORDER BY recu_le DESC",
        (int(officine["id"]),),
    ).fetchall()
    fiche["copies_journal"] = [dict(ligne) for ligne in copies]
    return fiche


def _officine_ou_404(conn: sqlite3.Connection, id_public: str) -> dict:
    officine = parc.obtenir_officine(conn, id_public)
    if officine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Officine inconnue.",
        )
    return officine


@routeur.post("/{id_public}/licence/suspendre")
def suspendre_licence(
    id_public: str,
    demande: DemandeMotif,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    operateur: dict = Depends(operateur_courant),
) -> dict:
    """Suspend une licence avec un motif, et journalise le geste."""
    officine = _officine_ou_404(conn, id_public)
    try:
        licence = parc.suspendre_licence(
            conn,
            int(officine["id"]),
            motif=demande.motif,
            operateur=operateur["nom_utilisateur"],
        )
    except parc.ErreurParc as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"id_public": officine["id_public"], "licence": licence}


@routeur.post("/{id_public}/licence/retablir")
def retablir_licence(
    id_public: str,
    demande: DemandeMotif,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    operateur: dict = Depends(operateur_courant),
) -> dict:
    """Rétablit une licence suspendue avec un motif, et journalise le geste."""
    officine = _officine_ou_404(conn, id_public)
    try:
        licence = parc.retablir_licence(
            conn,
            int(officine["id"]),
            motif=demande.motif,
            operateur=operateur["nom_utilisateur"],
        )
    except parc.ErreurParc as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {"id_public": officine["id_public"], "licence": licence}
