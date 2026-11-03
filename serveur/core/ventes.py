"""Ventes : enregistrement d'un panier, décrément du stock, historique, statistiques.

Une vente est UNE transaction : soit tout est enregistré (la vente, ses lignes,
la décrémentation du stock, la facture normalisée et l'entrée d'audit), soit rien.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from . import config, facturation, partenaires, stock
from .base_donnees import transaction
from .securite import journaliser_sans_commit

MODES_PAIEMENT: tuple[str, ...] = ("especes", "momo", "carte")


def decomposition_ttc(total_ttc_min: int) -> dict:
    """Décompose un total TTC en HT / TVA (TVA « en dedans »).

    HT = TTC / (1 + taux), TVA = TTC - HT. Arrondis au franc près.
    """
    if config.TVA_TAUX <= 0:
        return {"ht_min": total_ttc_min, "tva_min": 0, "ttc_min": total_ttc_min}
    ht = round(total_ttc_min / (1 + config.TVA_TAUX))
    return {"ht_min": ht, "tva_min": total_ttc_min - ht, "ttc_min": total_ttc_min}


class ErreurVente(Exception):
    """Problème métier sur une vente (panier vide, stock insuffisant…)."""


class ErreurControle(ErreurVente):
    """Vente d'un produit contrôlé (stupéfiant/psychotrope) sans habilitation."""


def enregistrer_vente(
    conn: sqlite3.Connection,
    lignes: list[dict],
    utilisateur_id: int,
    *,
    client_nom: str = "",
    client_telephone: str = "",
    mode_paiement: str = "especes",
    reference_paiement: str = "",
    autorise_controles: bool = False,
) -> dict:
    """Enregistre une vente complète et renvoie son détail (avec facture).

    lignes : liste de {"medicament_id": int, "quantite": int}.
    Les doublons d'un même article sont additionnés AVANT la vérification du
    stock : on ne peut jamais vendre plus que ce qui est réellement disponible.
    Chaque vente validée reçoit une facture au numéro normalisé (MECeF local).
    """
    if not lignes:
        raise ErreurVente("Le panier est vide.")
    if mode_paiement not in MODES_PAIEMENT:
        raise ErreurVente(
            f"Mode de paiement inconnu : {mode_paiement}. "
            f"Modes possibles : {', '.join(MODES_PAIEMENT)}."
        )

    # 1) Agréger les quantités par médicament, en validant chaque ligne.
    quantites: dict[int, int] = {}
    for ligne in lignes:
        try:
            medicament_id = int(ligne["medicament_id"])
            quantite = int(ligne["quantite"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ErreurVente(
                "Chaque ligne doit contenir medicament_id et quantite (entiers)."
            ) from exc
        if quantite <= 0:
            raise ErreurVente("La quantité doit être un entier strictement positif.")
        quantites[medicament_id] = quantites.get(medicament_id, 0) + quantite

    # 2) Vérifier tout le panier AVANT d'écrire, puis tout écrire d'un bloc.
    with transaction(conn):
        total_min = 0
        detail: list[tuple[dict, int]] = []
        for medicament_id, quantite in quantites.items():
            try:
                medicament = stock.obtenir_medicament(conn, medicament_id)
            except stock.MedicamentIntrouvable as exc:
                raise ErreurVente(str(exc)) from exc
            if medicament["stock"] < quantite:
                raise ErreurVente(
                    f"Stock insuffisant pour « {medicament['nom']} » : "
                    f"{medicament['stock']} disponible(s)."
                )
            # Règle réglementaire : produits contrôlés (stupéfiants/psychotropes)
            # réservés aux comptes habilités.
            if medicament["controle"] and not autorise_controles:
                raise ErreurControle(
                    f"« {medicament['nom']} » est un produit contrôlé : "
                    "vente réservée aux comptes habilités."
                )
            total_min += medicament["prix_vente_min"] * quantite
            detail.append((medicament, quantite))

        client_id = partenaires.trouver_ou_creer_client(
            conn, client_nom, client_telephone, utilisateur_id=utilisateur_id
        )
        curseur = conn.execute(
            """
            INSERT INTO ventes (utilisateur_id, client_id, total_min, mode_paiement, reference_paiement)
            VALUES (?, ?, ?, ?, ?)
            """,
            (utilisateur_id, client_id, total_min, mode_paiement, reference_paiement.strip()),
        )
        vente_id = curseur.lastrowid
        for medicament, quantite in detail:
            conn.execute(
                """
                INSERT INTO lignes_vente (vente_id, medicament_id, quantite, prix_unitaire_min, prix_achat_min)
                VALUES (?, ?, ?, ?, ?)
                """,
                (vente_id, medicament["id"], quantite,
                 medicament["prix_vente_min"], medicament["prix_achat_min"]),
            )
            conn.execute(
                "UPDATE medicaments SET stock = stock - ?, modifie_le = datetime('now') WHERE id = ?",
                (quantite, medicament["id"]),
            )
        numero_facture = facturation.creer_facture_sans_commit(
            conn, vente_id, datetime.now().strftime("%Y")
        )
        journaliser_sans_commit(
            conn, utilisateur_id, "vente",
            f"Vente n°{vente_id} : {len(detail)} article(s), total {total_min}, "
            f"paiement {mode_paiement}, facture {numero_facture}",
        )

    return obtenir_vente(conn, vente_id)


# --- Lecture --------------------------------------------------------------

def obtenir_vente(conn: sqlite3.Connection, vente_id: int) -> dict:
    """Renvoie une vente avec ses lignes, sa facture et son client."""
    vente = conn.execute(
        """
        SELECT v.*, COALESCE(c.nom, '') AS client_nom, COALESCE(c.telephone, '') AS client_telephone,
               f.numero AS facture_numero, f.cree_le AS facture_cree_le,
               u.nom_utilisateur AS vendeur
        FROM ventes v
        LEFT JOIN clients c ON c.id = v.client_id
        LEFT JOIN factures f ON f.vente_id = v.id
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        WHERE v.id = ?
        """,
        (vente_id,),
    ).fetchone()
    if vente is None:
        raise ErreurVente(f"Aucune vente avec l'identifiant {vente_id}.")
    lignes = conn.execute(
        """
        SELECT l.quantite, l.prix_unitaire_min, l.prix_achat_min, m.nom, m.code
        FROM lignes_vente l
        JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.vente_id = ?
        """,
        (vente_id,),
    ).fetchall()
    marge_min = sum(
        (ligne["prix_unitaire_min"] - ligne["prix_achat_min"]) * ligne["quantite"]
        for ligne in lignes
    )
    fiscal = decomposition_ttc(vente["total_min"])
    return {
        "id": vente["id"],
        "utilisateur_id": vente["utilisateur_id"],
        "vendeur": vente["vendeur"],
        "client_id": vente["client_id"],
        "client_nom": vente["client_nom"],
        "client_telephone": vente["client_telephone"],
        "total_min": vente["total_min"],           # TTC
        "ht_min": fiscal["ht_min"],
        "tva_min": fiscal["tva_min"],
        "marge_min": marge_min,                    # marge brute (vente - achat figé)
        "mode_paiement": vente["mode_paiement"],
        "reference_paiement": vente["reference_paiement"],
        "statut": vente["statut"],
        "facture_numero": vente["facture_numero"],
        "facture_cree_le": vente["facture_cree_le"],
        "cree_le": vente["cree_le"],
        "lignes": [dict(ligne) for ligne in lignes],
    }


def lister_ventes(conn: sqlite3.Connection, *, limite: int = 100) -> list[dict]:
    """L'historique des ventes, la plus récente en premier, avec vendeur, facture, client et marge."""
    lignes = conn.execute(
        """
        SELECT v.id, v.total_min, v.mode_paiement, v.statut, v.cree_le,
               u.nom_utilisateur AS vendeur,
               COALESCE(c.nom, '') AS client_nom,
               f.numero AS facture_numero,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge_min
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        LEFT JOIN clients c ON c.id = v.client_id
        LEFT JOIN factures f ON f.vente_id = v.id
        LEFT JOIN lignes_vente l ON l.vente_id = v.id
        GROUP BY v.id
        ORDER BY v.id DESC
        LIMIT ?
        """,
        (limite,),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def statistiques(conn: sqlite3.Connection) -> dict:
    """Quelques chiffres pour le tableau de bord (ventes valides uniquement).

    Marge = ventes TTC - achats figés à la vente ; TVA collectée sur la journée.
    """
    nb_medicaments = conn.execute(
        "SELECT COUNT(*) AS n FROM medicaments"
    ).fetchone()["n"]
    nb_alertes = conn.execute(
        "SELECT COUNT(*) AS n FROM medicaments WHERE stock <= seuil_alerte"
    ).fetchone()["n"]
    jour = conn.execute(
        """
        SELECT COALESCE(SUM(v.total_min), 0) AS total,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge,
               COUNT(DISTINCT v.id) AS nb
        FROM ventes v
        LEFT JOIN lignes_vente l ON l.vente_id = v.id
        WHERE v.statut = 'validee' AND date(v.cree_le) = date('now')
        """
    ).fetchone()
    fiscal = decomposition_ttc(jour["total"])
    return {
        "nb_medicaments": nb_medicaments,
        "nb_alertes": nb_alertes,
        "total_ventes_jour_min": jour["total"],
        "marge_jour_min": jour["marge"],
        "tva_jour_min": fiscal["tva_min"],
        "nb_ventes_jour": jour["nb"],
    }


# --- Annulation (retour) ----------------------------------------------------

def annuler_vente(
    conn: sqlite3.Connection,
    vente_id: int,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Annule une vente : stock restauré, statut « annulee », audit.

    La facture et les lignes restent en base (l'historique est intact) : le
    statut « annulee » et l'entrée d'audit tracent l'opération.
    """
    vente = conn.execute("SELECT * FROM ventes WHERE id = ?", (vente_id,)).fetchone()
    if vente is None:
        raise ErreurVente(f"Aucune vente avec l'identifiant {vente_id}.")
    if vente["statut"] == "annulee":
        raise ErreurVente("Cette vente est déjà annulée.")
    lignes = conn.execute(
        "SELECT medicament_id, quantite FROM lignes_vente WHERE vente_id = ?",
        (vente_id,),
    ).fetchall()
    with transaction(conn):
        conn.execute(
            "UPDATE ventes SET statut = 'annulee' WHERE id = ?", (vente_id,)
        )
        for ligne in lignes:
            conn.execute(
                "UPDATE medicaments SET stock = stock + ?, modifie_le = datetime('now') WHERE id = ?",
                (ligne["quantite"], ligne["medicament_id"]),
            )
        journaliser_sans_commit(
            conn, utilisateur_id, "annulation_vente",
            f"Annulation de la vente n°{vente_id} (stock restauré)",
        )
    return obtenir_vente(conn, vente_id)
