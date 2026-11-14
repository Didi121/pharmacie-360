"""Routes des commandes fournisseurs : préparation, suggestions, envoi, réception."""
from __future__ import annotations

import csv
import io
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response, status

from .. import dependances, schemas
from ...core import analyses, commandes
from ...core.analyses import _proteger_csv

routeur = APIRouter(prefix="/api", tags=["commandes"])


@routeur.get("/suggestions")
def suggestions(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """La suggestion de commande (fin de journée) : produits à réapprovisionner."""
    return commandes.suggestions(conn)


@routeur.get("/commandes")
def lister(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    return commandes.lister_commandes(conn)


@routeur.get("/commandes/relances")
def lister_relances(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Commandes envoyées et non reçues depuis plus de 7 jours."""
    return commandes.relances(conn)


@routeur.get("/commandes/{commande_id}")
def detail(
    commande_id: int,
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return commandes.obtenir_commande(conn, commande_id)
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@routeur.post("/commandes", status_code=status.HTTP_201_CREATED)
def creer(
    demande: schemas.DemandeCommande,
    autorise: dict = Depends(dependances.exiger_permission("creer_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        return commandes.creer_commande(
            conn, demande.fournisseur_id,
            [ligne.model_dump() for ligne in demande.lignes],
            utilisateur_id=autorise["id"],
            memoriser_fournisseur=demande.memoriser_fournisseur,
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.put("/commandes/{commande_id}")
def modifier(
    commande_id: int,
    demande: schemas.DemandeModificationCommande,
    autorise: dict = Depends(dependances.exiger_permission("creer_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Modifie un brouillon : grossiste, quantités, articles retirés ou ajoutés.

    Le stock n'est pas touché. Une commande envoyée ou reçue est refusée : il
    faut alors la réceptionner (ou en créer une nouvelle pour le reliquat).
    """
    try:
        return commandes.modifier_commande_brouillon(
            conn, commande_id, demande.fournisseur_id,
            [ligne.model_dump() for ligne in demande.lignes],
            utilisateur_id=autorise["id"],
            memoriser_fournisseur=demande.memoriser_fournisseur,
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/commandes/{commande_id}/statut")
def changer_statut(
    commande_id: int,
    demande: schemas.DemandeStatutCommande,
    utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Fait avancer une commande : l'envoi et la réception sont deux permissions distinctes."""
    permission = "envoyer_commande" if demande.statut == "envoyee" else "recevoir_commande"
    if permission not in utilisateur.get("permissions", []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Opération non autorisée pour ce compte (permission « {permission} » manquante).",
        )
    try:
        return commandes.changer_statut(
            conn, commande_id, demande.statut,
            utilisateur_id=utilisateur["id"],
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/commandes/{commande_id}/receptionner")
def receptionner(
    commande_id: int,
    demande: schemas.DemandeReception,
    autorise: dict = Depends(dependances.exiger_permission("recevoir_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Réceptionne une commande envoyée : les quantités réellement livrées entrent en stock.

    Chantier K (issue #33), en une seule validation : prix public accepté de
    tout compte qui a « recevoir_commande » ; prix d'achat et montant HT
    appliqués seulement avec « voir_prix_achat » (ignorés sinon). TVA, AIB et
    TTC sont calculés, enregistrés et renvoyés sous la clé « fiscal ».
    """
    try:
        return analyses.masquer_couts(
            commandes.receptionner_commande(
                conn, commande_id,
                [ligne.model_dump() for ligne in demande.lignes],
                utilisateur_id=autorise["id"],
                appliquer_prix_achat=(
                    "voir_prix_achat" in autorise.get("permissions", [])
                ),
            ),
            permissions=autorise.get("permissions"),
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.get("/export/commandes/{commande_id}")
def export_commande_csv(
    commande_id: int,
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Export CSV d'une commande (à transmettre au fournisseur)."""
    try:
        commande = commandes.obtenir_commande(conn, commande_id)
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(tampon, fieldnames=["code", "nom", "quantite"], delimiter=";")
    ecrivain.writeheader()
    for ligne in commande["lignes"]:
        # Même protection que l'export des ventes : un nom ou un code commençant
        # par =, +, - ou @ ne doit pas devenir une formule dans le tableur.
        ecrivain.writerow({
            "code": _proteger_csv(ligne["code"]),
            "nom": _proteger_csv(ligne["nom"]),
            "quantite": ligne["quantite"],
        })
    return Response(
        content=tampon.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="commande-{commande_id}.csv"'},
    )


@routeur.get("/export/suggestions")
def export_suggestions_csv(
    _autorise: dict = Depends(dependances.exiger_module("commandes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Export CSV de la suggestion de fin de journée."""
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(
        tampon,
        fieldnames=["code", "nom", "fournisseur", "stock", "besoin", "a_commander"],
        delimiter=";",
    )
    ecrivain.writeheader()
    for s in commandes.suggestions(conn):
        ecrivain.writerow({
            "code": _proteger_csv(s["code"]),
            "nom": _proteger_csv(s["nom"]),
            "fournisseur": _proteger_csv(s["fournisseur_nom"]),
            "stock": s["stock"],
            "besoin": s["besoin"],
            "a_commander": s["a_commander"],
        })
    return Response(
        content=tampon.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="suggestions.csv"'},
    )


@routeur.delete("/commandes/{commande_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer(
    commande_id: int,
    autorise: dict = Depends(dependances.exiger_permission("creer_commande")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    try:
        commandes.supprimer_commande(
            conn, commande_id, utilisateur_id=autorise["id"]
        )
    except commandes.ErreurCommande as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
