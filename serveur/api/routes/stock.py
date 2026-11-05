"""Routes du stock : médicaments, alertes, réapprovisionnement."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import dependances, schemas
from ...core import stock

routeur = APIRouter(prefix="/api", tags=["stock"])


@routeur.get("/medicaments")
def lister(
    recherche: str = "",
    en_alerte: bool = False,
    _utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Liste les médicaments (recherche et filtre « en alerte » facultatifs)."""
    return stock.lister_medicaments(conn, recherche=recherche, en_alerte=en_alerte)


@routeur.get("/alertes")
def alertes(
    _utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les médicaments au seuil d'alerte ou en dessous."""
    return stock.lister_alertes(conn)


@routeur.get("/peremptions")
def peremptions(
    _utilisateur: dict = Depends(dependances.utilisateur_courant),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les médicaments périmés ou proches de la péremption (90 jours)."""
    return stock.lister_peremptions(conn)


@routeur.post("/medicaments", status_code=status.HTTP_201_CREATED)
def ajouter(
    demande: schemas.DemandeMedicament,
    autorise: dict = Depends(dependances.exiger_permission("ajouter_produit")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Ajoute un médicament (réservé aux pharmaciens)."""
    try:
        identifiant = stock.ajouter_medicament(
            conn, utilisateur_id=autorise["id"], **demande.model_dump()
        )
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return stock.obtenir_medicament(conn, identifiant)


@routeur.put("/medicaments/{medicament_id}")
def modifier(
    medicament_id: int,
    demande: schemas.DemandeModificationMedicament,
    autorise: dict = Depends(dependances.exiger_permission("modifier_produit")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Modifie un médicament (réservé aux pharmaciens)."""
    # exclude_unset : seuls les champs réellement envoyés sont modifiés ;
    # on écarte aussi les null explicites.
    champs = {
        champ: valeur
        for champ, valeur in demande.model_dump(exclude_unset=True).items()
        if valeur is not None
    }
    try:
        return stock.modifier_medicament(
            conn, medicament_id, utilisateur_id=autorise["id"], **champs
        )
    except stock.MedicamentIntrouvable as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/medicaments/{medicament_id}/reapprovisionner")
def reapprovisionner(
    medicament_id: int,
    demande: schemas.DemandeReapprovisionnement,
    autorise: dict = Depends(dependances.exiger_permission("entree_stock")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Entrée de stock : quantité reçue + traçabilité (lot, péremption, fournisseur)."""
    try:
        return stock.reapprovisionner(
            conn, medicament_id, demande.quantite,
            utilisateur_id=autorise["id"],
            numero_lot=demande.numero_lot,
            date_peremption=demande.date_peremption,
            fournisseur_id=demande.fournisseur_id,
        )
    except stock.MedicamentIntrouvable as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/inventaire", status_code=status.HTTP_201_CREATED)
def inventaire(
    demande: schemas.DemandeInventaire,
    autorise: dict = Depends(dependances.exiger_permission("inventaire")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Enregistre le comptage d'un inventaire en BROUILLON (aucun effet sur le stock).

    Les écarts renvoyés sont indicatifs ; la validation
    (POST /inventaire/{id}/valider) applique ensuite les quantités comptées
    et trace chaque écart dans le journal avant/après.
    """
    ajustements = [ligne.model_dump() for ligne in demande.ajustements]
    try:
        return stock.enregistrer_inventaire(
            conn, ajustements,
            utilisateur_id=autorise["id"],
            autorise_controles=(
                "gerer_produits_controles" in autorise.get("permissions", [])
            ),
        )
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.post("/inventaire/{inventaire_id}/valider")
def valider_inventaire(
    inventaire_id: int,
    autorise: dict = Depends(dependances.exiger_permission("inventaire")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Valide un inventaire en brouillon : applique le stock compté et journalise chaque écart.

    Réservé aux comptes qui ont la permission « inventaire » (403 sinon).
    Chaque ligne modifiée est tracée : ancienne/nouvelle quantité, opérateur,
    date (horloge Africa/Porto-Novo) et numéro de lot concerné.
    """
    try:
        return stock.valider_inventaire(
            conn, inventaire_id,
            utilisateur_id=autorise["id"],
            autorise_controles=(
                "gerer_produits_controles" in autorise.get("permissions", [])
            ),
        )
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@routeur.delete("/medicaments/{medicament_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer(
    medicament_id: int,
    autorise: dict = Depends(dependances.exiger_permission("supprimer_produit")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Supprime un médicament (réservé aux pharmaciens)."""
    try:
        stock.supprimer_medicament(
            conn, medicament_id, utilisateur_id=autorise["id"]
        )
    except stock.MedicamentIntrouvable as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except stock.ErreurStock as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
