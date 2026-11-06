"""Fiscalité des factures FOURNISSEURS (chantier K, issue #33).

À la réception d'une commande et à l'entrée en stock, la facture du fournisseur
porte un montant HT, de la TVA (si applicable) et l'AIB (Acompte sur Impôt assis
sur les Bénéfices) que l'acheteur retient à la source. Tout est calculé ici en
ENTIERS FCFA : les taux sont des pour cent entiers venus de la configuration
(comme PHARMACIE_TVA), jamais de flottant monétaire.

AIB = arrondi au franc de HT × taux / 100 :
- marchandises d'un fournisseur avec IFU actif : AIB_MARCHANDISES_IFU_POURCENT (1 % par défaut) ;
- sans IFU (ou IFU désactivé) : AIB_SANS_IFU_POURCENT (5 % par défaut) ;
- prestations avec IFU : AIB_PRESTATIONS_IFU_POURCENT (3 % par défaut) — réservé
  à un usage futur, aucune prestation n'entre en stock.

Le « net à payer » au fournisseur est TTC − AIB : l'AIB n'est pas versé au
fournisseur, il est reversé à l'administration fiscale par l'acheteur.
"""
from __future__ import annotations

import sqlite3

from . import config


def taux_tva_produit_pourcent(tva_taux: int) -> int:
    """Le taux de TVA effectif d'un produit, en pour cent entier.

    -1 = exonéré (0 %) ; 0 = taux global de la configuration (18 % par défaut) ;
    1..100 = le taux propre du produit.
    """
    if tva_taux == -1:
        return 0
    if tva_taux == 0:
        return config.TVA_TAUX_POURCENT
    return tva_taux


def _arrondi_pourcent(montant: int, taux_pourcent: int) -> int:
    """L'arrondi au franc de montant × taux % (entiers uniquement)."""
    return (montant * taux_pourcent + 50) // 100


def tva_sur_ht(montant_ht_min: int, tva_taux_produit: int) -> int:
    """La TVA d'un montant HT, au taux du produit (entier FCFA)."""
    return _arrondi_pourcent(montant_ht_min, taux_tva_produit_pourcent(tva_taux_produit))


def resoudre_tva_ligne(
    tva_taux_produit: int,
    tva_ligne: int | None = None,
) -> tuple[int, str]:
    """Le taux de TVA à appliquer à UNE ligne de facture fournisseur.

    tva_ligne :
    - None → taux du produit (comportement historique) ;
    - -1 → exonéré pour cette ligne seulement (le produit ne change pas) ;
    - 1..100 → taux explicite pour cette ligne seulement.

    Renvoie (taux_effectif_pour_calcul, libellé_journal).
    Le 0 est refusé : il n'a plus de sens depuis le chantier G.
    """
    if tva_ligne is None:
        return tva_taux_produit, "taux du produit"
    if isinstance(tva_ligne, bool) or not isinstance(tva_ligne, int):
        raise ValueError("Le taux de TVA de la ligne doit être un entier.")
    if tva_ligne == 0:
        raise ValueError(
            "Le taux de TVA de la ligne doit être -1 (exonéré) ou un taux "
            "explicite entre 1 et 100 (0 n'a plus de sens)."
        )
    if tva_ligne == -1:
        return -1, "exonéré (ajusté à la réception)"
    if 1 <= tva_ligne <= 100:
        return tva_ligne, f"taux saisi {tva_ligne} %"
    raise ValueError(
        "Le taux de TVA de la ligne doit être -1 (exonéré) ou un taux "
        "explicite entre 1 et 100."
    )

def aib_sur_ht(montant_ht_min: int, ifu_actif: bool) -> int:
    """L'AIB d'un montant HT : 1 % (marchandises, IFU actif) ou 5 % (sans IFU)."""
    taux = (
        config.AIB_MARCHANDISES_IFU_POURCENT
        if ifu_actif
        else config.AIB_SANS_IFU_POURCENT
    )
    return _arrondi_pourcent(montant_ht_min, taux)


def montants_ligne(montant_ht_min: int, tva_taux_produit: int, ifu_actif: bool) -> dict:
    """HT, TVA, AIB, TTC et net à payer d'une ligne de facture fournisseur.

    Tous les montants sont des entiers FCFA. Le net à payer (TTC − AIB) n'est
    pas stocké : il se déduit toujours des deux montants enregistrés.
    """
    tva_min = tva_sur_ht(montant_ht_min, tva_taux_produit)
    aib_min = aib_sur_ht(montant_ht_min, ifu_actif)
    ttc_min = montant_ht_min + tva_min
    return {
        "montant_ht_min": montant_ht_min,
        "tva_min": tva_min,
        "aib_min": aib_min,
        "ttc_min": ttc_min,
        "net_a_payer_min": ttc_min - aib_min,
    }


def ifu_fournisseur_connu(conn: sqlite3.Connection, fournisseur_id: int | None) -> bool:
    """L'indicateur IFU d'un fournisseur : vrai si actif, faux si la fiche porte
    l'indicateur désactivé, et vrai si la fiche est introuvable (la valeur par
    défaut du schéma est « IFU actif »)."""
    if fournisseur_id:
        ligne = conn.execute(
            "SELECT ifu_actif FROM fournisseurs WHERE id = ?", (fournisseur_id,)
        ).fetchone()
        if ligne is not None:
            return bool(ligne["ifu_actif"])
    return True


def enregistrer_ligne_facture_sans_commit(
    conn: sqlite3.Connection,
    *,
    facture_id: int | None,
    medicament_id: int,
    quantite: int,
    prix_achat_min: int,
    tva_taux_produit: int,
    montant_ht_min: int,
    ifu_actif: bool,
) -> dict:
    """Calcule les montants fiscaux d'une ligne et, si la facture existe déjà
    (facture_id fourni), écrit la ligne de facture fournisseur SANS valider.

    Renvoie les montants calculés pour que l'appelant les affiche et les
    totalise. La ligne porte le prix d'achat réellement appliqué (celui de la
    réception, pas le prix courant du catalogue).
    """
    montants = montants_ligne(montant_ht_min, tva_taux_produit, ifu_actif)
    if facture_id is not None:
        conn.execute(
            """
            INSERT INTO lignes_facture_fournisseur
                (facture_id, medicament_id, quantite, prix_achat_min,
                 montant_ht_min, tva_min, aib_min, ttc_min)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                facture_id, medicament_id, quantite, prix_achat_min,
                montants["montant_ht_min"], montants["tva_min"],
                montants["aib_min"], montants["ttc_min"],
            ),
        )
    return montants


def creer_facture_sans_commit(
    conn: sqlite3.Connection,
    *,
    commande_id: int | None,
    fournisseur_id: int | None,
    utilisateur_id: int | None,
) -> int:
    """Crée la facture fournisseur d'une réception ou d'une entrée (sans valider)
    et renvoie son identifiant. Les totaux sont mis à jour par l'appelant."""
    curseur = conn.execute(
        """
        INSERT INTO factures_fournisseurs (commande_id, fournisseur_id, utilisateur_id)
        VALUES (?, ?, ?)
        """,
        (commande_id, fournisseur_id, utilisateur_id),
    )
    return curseur.lastrowid


def cloturer_facture_sans_commit(
    conn: sqlite3.Connection,
    facture_id: int,
    lignes: list[dict],
) -> dict:
    """Écrit les totaux d'une facture fournisseur (somme de ses lignes, sans valider)
    et renvoie le résumé fiscal complet pour la réponse de l'API."""
    totaux = {
        "montant_ht_min": sum(ligne["montant_ht_min"] for ligne in lignes),
        "tva_min": sum(ligne["tva_min"] for ligne in lignes),
        "aib_min": sum(ligne["aib_min"] for ligne in lignes),
        "ttc_min": sum(ligne["ttc_min"] for ligne in lignes),
    }
    totaux["net_a_payer_min"] = totaux["ttc_min"] - totaux["aib_min"]
    conn.execute(
        """
        UPDATE factures_fournisseurs
        SET montant_ht_min = ?, tva_min = ?, aib_min = ?, ttc_min = ?
        WHERE id = ?
        """,
        (totaux["montant_ht_min"], totaux["tva_min"], totaux["aib_min"],
         totaux["ttc_min"], facture_id),
    )
    return totaux
