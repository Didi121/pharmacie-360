"""Commandes fournisseurs : préparation, envoi, réception, suggestions.

La suggestion de fin de journée propose, pour chaque produit rattaché à un
fournisseur, la quantité à commander pour couvrir le besoin estimé :
besoin = max(seuil d'alerte × 2, ventes des 7 derniers jours).
"""
from __future__ import annotations

import sqlite3

from .base_donnees import transaction
from .securite import journaliser_sans_commit
from .stock import _valider_date

STATUTS: tuple[str, ...] = ("brouillon", "envoyee", "recue")


class ErreurCommande(Exception):
    """Problème métier sur une commande."""


# --- Suggestions -------------------------------------------------------------

def suggestions(conn: sqlite3.Connection) -> list[dict]:
    """Les produits à commander, avec la quantité suggérée.

    Seuls les produits rattachés à un fournisseur sont proposés (on ne peut
    commander que chez un fournisseur connu).
    """
    lignes = conn.execute(
        """
        SELECT m.id, m.code, m.nom, m.stock, m.seuil_alerte, m.fournisseur_id, f.nom AS fournisseur_nom,
               COALESCE(SUM(CASE WHEN v.statut = 'validee' AND v.cree_le >= datetime('now', '-7 days')
                                 THEN l.quantite ELSE 0 END), 0) AS ventes_7j
        FROM medicaments m
        JOIN fournisseurs f ON f.id = m.fournisseur_id
        LEFT JOIN lignes_vente l ON l.medicament_id = m.id
        LEFT JOIN ventes v ON v.id = l.vente_id
        GROUP BY m.id
        ORDER BY m.nom COLLATE NOCASE
        """
    ).fetchall()
    resultat: list[dict] = []
    for ligne in lignes:
        besoin = max(ligne["seuil_alerte"] * 2, ligne["ventes_7j"])
        a_commander = max(0, besoin - ligne["stock"])
        if a_commander <= 0:
            continue
        resultat.append({
            "medicament_id": ligne["id"],
            "code": ligne["code"],
            "nom": ligne["nom"],
            "stock": ligne["stock"],
            "seuil_alerte": ligne["seuil_alerte"],
            "ventes_7j": ligne["ventes_7j"],
            "besoin": besoin,
            "a_commander": a_commander,
            "fournisseur_id": ligne["fournisseur_id"],
            "fournisseur_nom": ligne["fournisseur_nom"],
        })
    return resultat


# --- Commandes ---------------------------------------------------------------

def creer_commande(
    conn: sqlite3.Connection,
    fournisseur_id: int,
    lignes: list[dict],
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Crée une commande « brouillon » chez un fournisseur."""
    fournisseur = conn.execute(
        "SELECT * FROM fournisseurs WHERE id = ?", (fournisseur_id,)
    ).fetchone()
    if fournisseur is None:
        raise ErreurCommande(f"Aucun fournisseur avec l'identifiant {fournisseur_id}.")
    if not lignes:
        raise ErreurCommande("La commande est vide.")
    with transaction(conn):
        curseur = conn.execute(
            "INSERT INTO commandes (fournisseur_id) VALUES (?)", (fournisseur_id,)
        )
        commande_id = curseur.lastrowid
        for ligne in lignes:
            try:
                medicament_id = int(ligne["medicament_id"])
                quantite = int(ligne["quantite"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ErreurCommande(
                    "Chaque ligne doit contenir medicament_id et quantite (entiers)."
                ) from exc
            if quantite <= 0:
                raise ErreurCommande("La quantité doit être un entier strictement positif.")
            medicament = conn.execute(
                "SELECT id, nom FROM medicaments WHERE id = ?", (medicament_id,)
            ).fetchone()
            if medicament is None:
                raise ErreurCommande(f"Aucun médicament avec l'identifiant {medicament_id}.")
            conn.execute(
                "INSERT INTO lignes_commande (commande_id, medicament_id, quantite) VALUES (?, ?, ?)",
                (commande_id, medicament_id, quantite),
            )
        journaliser_sans_commit(
            conn, utilisateur_id, "creation_commande",
            f"Commande n°{commande_id} chez « {fournisseur['nom']} » ({len(lignes)} ligne(s))",
        )
    return obtenir_commande(conn, commande_id)


def lister_commandes(conn: sqlite3.Connection) -> list[dict]:
    lignes = conn.execute(
        """
        SELECT c.id, c.statut, c.cree_le, c.envoye_le, f.nom AS fournisseur_nom,
               COUNT(l.id) AS nb_lignes, COALESCE(SUM(l.quantite), 0) AS nb_articles
        FROM commandes c
        JOIN fournisseurs f ON f.id = c.fournisseur_id
        LEFT JOIN lignes_commande l ON l.commande_id = c.id
        GROUP BY c.id
        ORDER BY c.id DESC
        """
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def obtenir_commande(conn: sqlite3.Connection, commande_id: int) -> dict:
    commande = conn.execute(
        """
        SELECT c.*, f.nom AS fournisseur_nom
        FROM commandes c JOIN fournisseurs f ON f.id = c.fournisseur_id
        WHERE c.id = ?
        """,
        (commande_id,),
    ).fetchone()
    if commande is None:
        raise ErreurCommande(f"Aucune commande avec l'identifiant {commande_id}.")
    lignes = conn.execute(
        """
        SELECT l.quantite, m.id AS medicament_id, m.code, m.nom
        FROM lignes_commande l JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.commande_id = ?
        """,
        (commande_id,),
    ).fetchall()
    return {**dict(commande), "lignes": [dict(ligne) for ligne in lignes]}


def changer_statut(
    conn: sqlite3.Connection,
    commande_id: int,
    statut: str,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Fait avancer une commande : brouillon → envoyee → recue.

    À la réception (« recue »), les quantités commandées entrent en stock.
    """
    if statut not in STATUTS:
        raise ErreurCommande(f"Statut inconnu : {statut}.")
    commande = obtenir_commande(conn, commande_id)
    ordre = {s: i for i, s in enumerate(STATUTS)}
    if ordre[statut] <= ordre[commande["statut"]]:
        raise ErreurCommande(
            f"Impossible de passer de « {commande['statut']} » à « {statut} »."
        )
    with transaction(conn):
        conn.execute(
            "UPDATE commandes SET statut = ?, envoye_le = datetime('now') WHERE id = ?",
            (statut, commande_id),
        )
        if statut == "recue":
            for ligne in commande["lignes"]:
                conn.execute(
                    "UPDATE medicaments SET stock = stock + ?, modifie_le = datetime('now') WHERE id = ?",
                    (ligne["quantite"], ligne["medicament_id"]),
                )
        journaliser_sans_commit(
            conn, utilisateur_id, f"commande_{statut}",
            f"Commande n°{commande_id} : statut « {statut} »"
            + (" (stock entré)" if statut == "recue" else ""),
        )
    return obtenir_commande(conn, commande_id)


def supprimer_commande(
    conn: sqlite3.Connection,
    commande_id: int,
    *,
    utilisateur_id: int | None = None,
) -> None:
    """Supprime une commande encore en brouillon (les autres restent dans l'historique)."""
    commande = obtenir_commande(conn, commande_id)
    if commande["statut"] != "brouillon":
        raise ErreurCommande("Seule une commande en brouillon peut être supprimée.")
    with transaction(conn):
        conn.execute("DELETE FROM commandes WHERE id = ?", (commande_id,))
        journaliser_sans_commit(
            conn, utilisateur_id, "suppression_commande", f"Suppression de la commande n°{commande_id}"
        )


def receptionner_commande(
    conn: sqlite3.Connection,
    commande_id: int,
    lignes: list[dict],
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Réceptionne une commande émise : les quantités RÉELLEMENT livrées entrent en stock.

    lignes : liste de {"medicament_id": int, "quantite": int, "numero_lot": str,
    "date_peremption": str}. Le fournisseur est celui de la commande. Chaque
    réception est journalisée avec le numéro de commande (traçabilité).
    """
    commande = obtenir_commande(conn, commande_id)
    if commande["statut"] != "envoyee":
        raise ErreurCommande("Seule une commande « envoyee » peut être réceptionnée.")
    if not lignes:
        raise ErreurCommande("La réception est vide.")
    medicaments_commande = {l["medicament_id"] for l in commande["lignes"]}
    with transaction(conn):
        for ligne in lignes:
            try:
                medicament_id = int(ligne["medicament_id"])
                quantite = int(ligne["quantite"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ErreurCommande(
                    "Chaque ligne doit contenir medicament_id et quantite (entiers)."
                ) from exc
            if medicament_id not in medicaments_commande:
                raise ErreurCommande(
                    f"L'article n°{medicament_id} ne fait pas partie de la commande n°{commande_id}."
                )
            if quantite <= 0:
                raise ErreurCommande("La quantité reçue doit être un entier strictement positif.")
            medicament = conn.execute(
                "SELECT * FROM medicaments WHERE id = ?", (medicament_id,)
            ).fetchone()
            lot = str(ligne.get("numero_lot", "")).strip()
            peremption = str(ligne.get("date_peremption", "")).strip()
            conn.execute(
                "UPDATE medicaments SET stock = stock + ?, modifie_le = datetime('now') WHERE id = ?",
                (quantite, medicament_id),
            )
            champs: dict[str, object] = {}
            if lot:
                champs["numero_lot"] = lot
            if peremption:
                champs["date_peremption"] = _valider_date(peremption)
            if champs:
                assignments = ", ".join(f"{champ} = ?" for champ in champs)
                conn.execute(
                    f"UPDATE medicaments SET {assignments}, modifie_le = datetime('now') WHERE id = ?",
                    (*champs.values(), medicament_id),
                )
            details = (
                f"Réception commande n°{commande_id} : +{quantite} pour « {medicament['nom']} »"
            )
            if lot:
                details += f" (lot {lot})"
            if peremption:
                details += f" (péremption {peremption})"
            journaliser_sans_commit(conn, utilisateur_id, "reception_commande", details)
        conn.execute(
            "UPDATE commandes SET statut = 'recue', envoye_le = datetime('now') WHERE id = ?",
            (commande_id,),
        )
    return obtenir_commande(conn, commande_id)
