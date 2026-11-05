"""Route d'analyse des ventes : filtres, totaux, regroupements.

Alimente l'écran « 🧾 Ventes / factures » (module « ventes ») : l'analyse est
une lecture enrichie des ventes, aucune écriture.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from .. import dependances
from ...core import analyses

routeur = APIRouter(prefix="/api", tags=["analyses"])


@routeur.get("/analyses/ventes")
def analyse_ventes(
    debut: str = "",
    fin: str = "",
    produit_id: int = 0,
    client_id: int = 0,
    mode_paiement: str = "",
    utilisateur_id: int = 0,
    utilisateur: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """L'analyse des ventes : liste filtrée, totaux et regroupements.

    Filtres : période (AAAA-MM-JJ, inclusive), produit, client, mode de
    paiement, opérateur. Les totaux ne comptent que les ventes validées.
    Les marges ne partent que vers les comptes qui ont la permission
    « voir_prix_achat ».
    """
    try:
        resultat = analyses.analyser_ventes(
            conn, debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
            mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
        )
    except analyses.ErreurAnalyse as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return analyses.masquer_couts(resultat, permissions=utilisateur.get("permissions"))
