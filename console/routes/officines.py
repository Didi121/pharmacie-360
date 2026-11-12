"""Écran Super admin : parc d'officines et dernières remontées (SA-12).

Les routes renvoient uniquement des données techniques : identité, statut de
licence, dates des dernières remontées sante/sauvegarde et nombre de copies
d'audit. Aucun prix, aucun client, aucun patient, aucun registre.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import base_donnees, parc
from ..dependances import obtenir_connexion
from .auth import operateur_courant

routeur = APIRouter(prefix="/api/officines", tags=["officines"])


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
