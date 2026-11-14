"""Routes des ventes : enregistrement, historique, détail, annulation, export."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response, status

from .. import dependances, schemas
from ...core import analyses, licence, ventes

routeur = APIRouter(prefix="/api", tags=["ventes"])


@routeur.post("/ventes", status_code=status.HTTP_201_CREATED)
def enregistrer(
    demande: schemas.DemandeVente,
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Enregistre une vente (module « caisse » requis pour tous les rôles), avec facture interne."""
    if "caisse" not in utilisateur.get("modules", []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Module « caisse » non accordé à ce compte (voir l'administrateur).",
        )
    autorise_controles = (
        "gerer_produits_controles" in utilisateur.get("permissions", [])
    )
    lignes = [ligne.model_dump() for ligne in demande.lignes]
    try:
        resultat = ventes.enregistrer_vente(
            conn, lignes, utilisateur_id=utilisateur["id"],
            client_nom=demande.client_nom,
            client_telephone=demande.client_telephone,
            mode_paiement=demande.mode_paiement,
            reference_paiement=demande.reference_paiement,
            autorise_controles=autorise_controles,
        )
        # Le comptoir encaisse sans voir les coûts : marge et prix d'achat ne
        # partent que vers les comptes qui ont la permission « voir_prix_achat ».
        return analyses.masquer_couts(
            resultat, permissions=utilisateur.get("permissions", [])
        )
    except licence.VenteBloquee as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except ventes.ErreurControle as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except ventes.ErreurVente as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.get("/ventes")
def historique(
    utilisateur: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """L'historique des ventes (réservé aux pharmaciens).

    La marge ne part que vers les comptes qui ont la permission
    « voir_prix_achat ».
    """
    return analyses.masquer_couts(
        ventes.lister_ventes(conn), permissions=utilisateur.get("permissions")
    )


@routeur.get("/ventes/{vente_id}")
def detail(
    vente_id: int,
    utilisateur: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Le détail complet d'une vente, avec facture et client.

    Marge et prix d'achat des lignes masqués sans la permission
    « voir_prix_achat ».
    """
    try:
        resultat = ventes.obtenir_vente(conn, vente_id)
    except ventes.ErreurVente as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return analyses.masquer_couts(resultat, permissions=utilisateur.get("permissions"))


@routeur.post("/ventes/{vente_id}/annuler")
def annuler(
    vente_id: int,
    autorise: dict = Depends(dependances.exiger_permission("annuler_vente")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Annule une vente (retour) : un avoir est créé, le stock est restauré, l'historique reste tracé."""
    try:
        resultat = ventes.annuler_vente(
            conn, vente_id, utilisateur_id=autorise["id"]
        )
    except ventes.ErreurVente as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return analyses.masquer_couts(resultat, permissions=autorise.get("permissions"))


@routeur.get("/export/ventes")
def export_csv(
    debut: str = "",
    fin: str = "",
    produit_id: int = 0,
    client_id: int = 0,
    mode_paiement: str = "",
    utilisateur_id: int = 0,
    utilisateur: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Export CSV enrichi des ventes, avec les mêmes filtres que l'analyse.

    Une ligne par vente : date, facture, vendeur, client (nom + téléphone),
    articles détaillés, total, marge, paiement et statut. Sans filtre,
    tout l'historique est exporté (comportement d'origine conservé).
    """
    try:
        contenu = analyses.exporter_ventes_csv(
            conn, debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
            mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
            voir_prix_achat="voir_prix_achat" in utilisateur.get("permissions", []),
        )
    except analyses.ErreurAnalyse as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=contenu,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ventes.csv"'},
    )


@routeur.get("/stats")
def stats(
    utilisateur: dict = Depends(dependances.exiger_module("tableau")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les chiffres du tableau de bord (réservé aux pharmaciens).

    Marge et valeur du stock ne partent que vers les comptes qui ont la
    permission « voir_prix_achat ».
    """
    return analyses.masquer_couts(
        ventes.statistiques(conn), permissions=utilisateur.get("permissions")
    )


@routeur.get("/rapport-caisse")
def rapport_caisse(
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Le rapport de caisse du jour : encaissements par mode de paiement + annulations.

    Accessible à tout compte qui encaisse (module « caisse ») ou voit le
    tableau de bord (module « tableau ») — pour tous les rôles. Qui y a
    accès se règle avec les modules du compte (écran 👥 Comptes).
    """
    modules = set(utilisateur.get("modules", []))
    if not modules & {"caisse", "tableau"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Module « caisse » ou « tableau » non accordé à ce compte.",
        )
    return ventes.rapport_caisse(conn)
