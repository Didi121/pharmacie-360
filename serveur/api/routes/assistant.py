"""Route de discussion avec l'assistant IA (phase 5)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import config
from ...services import assistant

routeur = APIRouter(prefix="/api", tags=["assistant"])


@routeur.post("/assistant/chat")
async def discuter(
    demande: schemas.DemandeQuestion,
    _utilisateur: dict = Depends(dependances.exiger_module("chat")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Répond à une question, avec un contexte strictement limité (liste blanche).

    Le module « chat » est requis : la discussion avec le modèle suit la coche
    du compte, comme les autres écrans.
    """
    contexte = assistant.construire_contexte(conn)
    modele = assistant.creer_assistant()
    try:
        reponse = await modele.repondre(demande.question, contexte)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Le modèle IA n'a pas répondu ({exc.__class__.__name__}).",
        ) from exc
    return {"reponse": reponse, "fournisseur": config.IA_FOURNISSEUR}
