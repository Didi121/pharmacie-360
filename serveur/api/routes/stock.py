"""Routes du stock : médicaments, alertes, réapprovisionnement."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, status

from .. import dependances, schemas
from ...core import analyses, stock

routeur = APIRouter(prefix="/api", tags=["stock"])


@routeur.get("/medicaments")
def lister(
    recherche: str = "",
    en_alerte: bool = False,
    limite: int = Query(
        0, ge=0, le=5000,
        description="Nombre maximum d'articles renvoyés (0 = tout).",
    ),
    utilisateur: dict = Depends(dependances.exiger_module("stock")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Liste les médicaments (recherche et filtre « en alerte » facultatifs).

    `limite` évite de renvoyer toute la base aux écrans de saisie. Le module
    « stock » est requis (comptoir inclus) ; le prix d'achat ne part que vers
    les comptes qui ont la permission « voir_prix_achat ».
    """
    liste = stock.lister_medicaments(
        conn, recherche=recherche, en_alerte=en_alerte, limite=limite
    )
    return analyses.masquer_couts(liste, permissions=utilisateur.get("permissions"))


@routeur.get("/medicaments/choix")
def lister_choix_medicaments(
    utilisateur: dict = Depends(dependances.exiger_module("ventes")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Liste légère id + nom (filtres d'analyse, sans calcul de stock)."""
    return stock.lister_medicaments_choix(conn)


@routeur.get("/medicaments/{medicament_id}")
def detail_medicament(
    medicament_id: int,
    utilisateur: dict = Depends(dependances.exiger_module("stock")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Une fiche médicament (évite de relire tout le catalogue pour la caisse)."""
    try:
        return analyses.masquer_couts(
            stock.obtenir_medicament(conn, medicament_id),
            permissions=utilisateur.get("permissions"),
        )
    except stock.MedicamentIntrouvable as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@routeur.get("/alertes")
def alertes(
    utilisateur: dict = Depends(dependances.exiger_un_module("stock", "tableau")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les médicaments au seuil d'alerte ou en dessous (prix d'achat masqué
    sans la permission « voir_prix_achat »).

    Module « stock » ou « tableau » : le comptoir et le tableau de bord.
    Un compte réduit aux autres menus ne lit plus le stock par cette route.
    """
    return analyses.masquer_couts(
        stock.lister_alertes(conn), permissions=utilisateur.get("permissions")
    )


@routeur.get("/peremptions")
def peremptions(
    utilisateur: dict = Depends(dependances.exiger_un_module("stock", "tableau")),
    conn: sqlite3.Connection = Depends(dependances.obtenir_connexion),
):
    """Les médicaments périmés ou proches de la péremption (90 jours).

    Le prix d'achat ne part que vers les comptes qui ont la permission
    « voir_prix_achat ».
    """
    return analyses.masquer_couts(
        stock.lister_peremptions(conn), permissions=utilisateur.get("permissions")
    )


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
    return analyses.masquer_couts(
        stock.obtenir_medicament(conn, identifiant),
        permissions=autorise.get("permissions"),
    )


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
        return analyses.masquer_couts(
            stock.modifier_medicament(
                conn, medicament_id, utilisateur_id=autorise["id"], **champs
            ),
            permissions=autorise.get("permissions"),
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
    """Entrée de stock : quantité reçue + traçabilité (lot, péremption, fournisseur).

    Chantier K (issue #33), en une seule validation : le prix public est
    accepté de tout compte qui a « entree_stock » ; le prix d'achat et le
    montant HT ne s'appliquent qu'avec la permission « voir_prix_achat »
    (sans elle, ils sont ignorés : les prix d'achat ne bougent pas).
    """
    try:
        return analyses.masquer_couts(
            stock.reapprovisionner(
                conn, medicament_id, demande.quantite,
                utilisateur_id=autorise["id"],
                numero_lot=demande.numero_lot,
                date_peremption=demande.date_peremption,
                fournisseur_id=demande.fournisseur_id,
                prix_achat_min=demande.prix_achat_min,
                prix_vente_min=demande.prix_vente_min,
                montant_ht_min=demande.montant_ht_min,
                tva_ligne=demande.tva_ligne,
                appliquer_prix_achat=(
                    "voir_prix_achat" in autorise.get("permissions", [])
                ),
            ),
            permissions=autorise.get("permissions"),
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
