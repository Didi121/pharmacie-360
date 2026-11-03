"""Ventes : enregistrement d'un panier, décrément du stock, historique, statistiques.

Une vente est UNE transaction : soit tout est enregistré (la vente, ses lignes,
la décrémentation du stock et l'entrée d'audit), soit rien n'est modifié.
"""
from __future__ import annotations

import sqlite3

from . import stock
from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurVente(Exception):
    """Problème métier sur une vente (panier vide, stock insuffisant…)."""


def enregistrer_vente(
    conn: sqlite3.Connection,
    lignes: list[dict],
    utilisateur_id: int,
) -> dict:
    """Enregistre une vente complète et renvoie son détail.

    lignes : liste de {"medicament_id": int, "quantite": int}.
    Les doublons d'un même article sont additionnés AVANT la vérification du
    stock : on ne peut jamais vendre plus que ce qui est réellement disponible.
    """
    if not lignes:
        raise ErreurVente("Le panier est vide.")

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
            total_min += medicament["prix_vente_min"] * quantite
            detail.append((medicament, quantite))

        curseur = conn.execute(
            "INSERT INTO ventes (utilisateur_id, total_min) VALUES (?, ?)",
            (utilisateur_id, total_min),
        )
        vente_id = curseur.lastrowid
        for medicament, quantite in detail:
            conn.execute(
                """
                INSERT INTO lignes_vente (vente_id, medicament_id, quantite, prix_unitaire_min)
                VALUES (?, ?, ?, ?)
                """,
                (vente_id, medicament["id"], quantite, medicament["prix_vente_min"]),
            )
            conn.execute(
                "UPDATE medicaments SET stock = stock - ?, modifie_le = datetime('now') WHERE id = ?",
                (quantite, medicament["id"]),
            )
        journaliser_sans_commit(
            conn, utilisateur_id, "vente",
            f"Vente n°{vente_id} : {len(detail)} article(s), total {total_min}",
        )

    return obtenir_vente(conn, vente_id)


# --- Lecture --------------------------------------------------------------

def obtenir_vente(conn: sqlite3.Connection, vente_id: int) -> dict:
    """Renvoie une vente avec le détail de ses lignes."""
    vente = conn.execute("SELECT * FROM ventes WHERE id = ?", (vente_id,)).fetchone()
    if vente is None:
        raise ErreurVente(f"Aucune vente avec l'identifiant {vente_id}.")
    lignes = conn.execute(
        """
        SELECT l.quantite, l.prix_unitaire_min, m.nom, m.code
        FROM lignes_vente l
        JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.vente_id = ?
        """,
        (vente_id,),
    ).fetchall()
    return {
        "id": vente["id"],
        "utilisateur_id": vente["utilisateur_id"],
        "total_min": vente["total_min"],
        "cree_le": vente["cree_le"],
        "lignes": [dict(ligne) for ligne in lignes],
    }


def lister_ventes(conn: sqlite3.Connection, *, limite: int = 100) -> list[dict]:
    """L'historique des ventes, la plus récente en premier, avec le nom du vendeur."""
    lignes = conn.execute(
        """
        SELECT v.id, v.total_min, v.cree_le, v.utilisateur_id, u.nom_utilisateur
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        ORDER BY v.id DESC
        LIMIT ?
        """,
        (limite,),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def statistiques(conn: sqlite3.Connection) -> dict:
    """Quelques chiffres pour le tableau de bord."""
    nb_medicaments = conn.execute(
        "SELECT COUNT(*) AS n FROM medicaments"
    ).fetchone()["n"]
    nb_alertes = conn.execute(
        "SELECT COUNT(*) AS n FROM medicaments WHERE stock <= seuil_alerte"
    ).fetchone()["n"]
    jour = conn.execute(
        """
        SELECT COALESCE(SUM(total_min), 0) AS total, COUNT(*) AS nb
        FROM ventes WHERE date(cree_le) = date('now')
        """
    ).fetchone()
    return {
        "nb_medicaments": nb_medicaments,
        "nb_alertes": nb_alertes,
        "total_ventes_jour_min": jour["total"],
        "nb_ventes_jour": jour["nb"],
    }
