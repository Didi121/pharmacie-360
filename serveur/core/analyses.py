"""Analyse des ventes : filtres, totaux, regroupements et export CSV.

Fonctions de lecture pures (aucune écriture) : elles reçoivent la connexion
SQLite en premier paramètre et restent testables telles quelles, sur une base
temporaire. Les montants sont des entiers, en unités mineures (FCFA).

Convention : les totaux et regroupements ne comptent que les ventes
« validee » (une vente annulée reste visible dans la liste, marquée, mais son
montant a été remboursé : il ne doit pas gonfler les chiffres).
"""
from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime

from .ventes import MODES_PAIEMENT


class ErreurAnalyse(Exception):
    """Problème sur une demande d'analyse (filtre invalide)."""


def _valider_date(texte: str, libelle: str) -> str:
    """Normalise une date de filtre AAAA-MM-JJ (vide = pas de borne)."""
    texte = str(texte).strip()
    if not texte:
        return ""
    try:
        datetime.strptime(texte, "%Y-%m-%d")
    except ValueError as exc:
        raise ErreurAnalyse(f"{libelle} doit être au format AAAA-MM-JJ.") from exc
    return texte


def _valider_identifiant(valeur: object, libelle: str) -> int:
    """Refuse les booléens et tout ce qui n'est pas un entier strictement positif."""
    if valeur in (None, "", 0):
        return 0
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur <= 0:
        raise ErreurAnalyse(f"{libelle} doit être un identifiant valide.")
    return valeur


def _filtres_ventes(
    *,
    debut: str = "",
    fin: str = "",
    produit_id: object = 0,
    client_id: object = 0,
    mode_paiement: str = "",
    utilisateur_id: object = 0,
) -> tuple[str, list[object]]:
    """Les conditions SQL partagées par toutes les requêtes ventes.

    Les conditions parlent de la table alias « v » (ventes) et de la colonne
    cree_le (dates en UTC, comparées par date()).
    """
    debut = _valider_date(debut, "La date de début")
    fin = _valider_date(fin, "La date de fin")
    if debut and fin and fin < debut:
        raise ErreurAnalyse("La date de fin doit être postérieure à la date de début.")
    mode = str(mode_paiement).strip()
    if mode and mode not in MODES_PAIEMENT:
        raise ErreurAnalyse(
            f"Mode de paiement inconnu : {mode}. "
            f"Modes possibles : {', '.join(MODES_PAIEMENT)}."
        )
    conditions: list[str] = []
    parametres: list[object] = []
    if debut:
        conditions.append("date(v.cree_le) >= ?")
        parametres.append(debut)
    if fin:
        conditions.append("date(v.cree_le) <= ?")
        parametres.append(fin)
    if mode:
        conditions.append("v.mode_paiement = ?")
        parametres.append(mode)
    client_id = _valider_identifiant(client_id, "Le client")
    if client_id:
        conditions.append("v.client_id = ?")
        parametres.append(client_id)
    utilisateur_id = _valider_identifiant(utilisateur_id, "L'opérateur")
    if utilisateur_id:
        conditions.append("v.utilisateur_id = ?")
        parametres.append(utilisateur_id)
    produit_id = _valider_identifiant(produit_id, "Le produit")
    if produit_id:
        conditions.append(
            "EXISTS (SELECT 1 FROM lignes_vente lv "
            "WHERE lv.vente_id = v.id AND lv.medicament_id = ?)"
        )
        parametres.append(produit_id)
    return " AND ".join(conditions), parametres


def analyser_ventes(
    conn: sqlite3.Connection,
    *,
    debut: str = "",
    fin: str = "",
    produit_id: object = 0,
    client_id: object = 0,
    mode_paiement: str = "",
    utilisateur_id: object = 0,
    limite: int = 500,
) -> dict:
    """L'analyse des ventes : liste filtrée, totaux et regroupements.

    Filtres : période (inclusive), produit, client, mode de paiement, opérateur.
    Les totaux et regroupements portent sur les ventes validées uniquement ;
    la liste montre aussi les ventes annulées (statut), plafonnée à `limite`
    pour garder l'affichage fluide (les totaux, eux, couvrent tout).
    """
    cond, parametres = _filtres_ventes(
        debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
    )
    where = f" WHERE {cond}" if cond else ""
    validees = f" WHERE v.statut = 'validee'{f' AND {cond}' if cond else ''}"

    ventes_lignes = conn.execute(
        f"""
        SELECT v.id, v.total_min, v.mode_paiement, v.statut, v.reference_paiement,
               v.cree_le, u.nom_utilisateur AS vendeur,
               COALESCE(c.nom, '') AS client_nom,
               COALESCE(c.telephone, '') AS client_telephone,
               f.numero AS facture_numero,
               COALESCE(SUM(l.quantite), 0) AS nb_articles,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge_min
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        LEFT JOIN clients c ON c.id = v.client_id
        LEFT JOIN factures f ON f.vente_id = v.id
        LEFT JOIN lignes_vente l ON l.vente_id = v.id
        {where}
        GROUP BY v.id
        ORDER BY v.id DESC
        LIMIT ?
        """,
        (*parametres, limite),
    ).fetchall()

    totaux = conn.execute(
        f"""
        SELECT COUNT(DISTINCT v.id) AS nb_ventes,
               COALESCE(SUM(v.total_min), 0) AS total_min,
               COALESCE(SUM(m.marge), 0) AS marge_min,
               COALESCE(SUM(q.quantite), 0) AS quantites
        FROM ventes v
        LEFT JOIN (SELECT vente_id, SUM(quantite) AS quantite
                   FROM lignes_vente GROUP BY vente_id) q ON q.vente_id = v.id
        LEFT JOIN (SELECT vente_id, SUM(quantite * (prix_unitaire_min - prix_achat_min)) AS marge
                   FROM lignes_vente GROUP BY vente_id) m ON m.vente_id = v.id
        {validees}
        """,
        parametres,
    ).fetchone()

    par_mode = conn.execute(
        f"""
        SELECT v.mode_paiement, COUNT(*) AS nombre, SUM(v.total_min) AS total_min
        FROM ventes v
        {validees}
        GROUP BY v.mode_paiement
        ORDER BY total_min DESC
        """,
        parametres,
    ).fetchall()

    par_jour = conn.execute(
        f"""
        SELECT date(v.cree_le) AS jour, COUNT(*) AS nombre,
               SUM(v.total_min) AS total_min, COALESCE(SUM(m.marge), 0) AS marge_min
        FROM ventes v
        LEFT JOIN (SELECT vente_id, SUM(quantite * (prix_unitaire_min - prix_achat_min)) AS marge
                   FROM lignes_vente GROUP BY vente_id) m ON m.vente_id = v.id
        {validees}
        GROUP BY jour
        ORDER BY jour
        """,
        parametres,
    ).fetchall()

    par_produit = conn.execute(
        f"""
        SELECT l.medicament_id, m.code, m.nom, SUM(l.quantite) AS quantite,
               SUM(l.quantite * l.prix_unitaire_min) AS total_min,
               SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)) AS marge_min
        FROM lignes_vente l
        JOIN ventes v ON v.id = l.vente_id
        JOIN medicaments m ON m.id = l.medicament_id
        {validees}
        GROUP BY l.medicament_id
        ORDER BY quantite DESC, m.nom COLLATE NOCASE
        """,
        parametres,
    ).fetchall()

    par_operateur = conn.execute(
        f"""
        SELECT v.utilisateur_id, u.nom_utilisateur AS operateur,
               COUNT(*) AS nombre, SUM(v.total_min) AS total_min
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        {validees}
        GROUP BY v.utilisateur_id
        ORDER BY total_min DESC
        """,
        parametres,
    ).fetchall()

    return {
        "ventes": [dict(ligne) for ligne in ventes_lignes],
        "totaux": dict(totaux),
        "par_mode_paiement": [dict(ligne) for ligne in par_mode],
        "par_jour": [dict(ligne) for ligne in par_jour],
        "par_produit": [dict(ligne) for ligne in par_produit],
        "par_operateur": [dict(ligne) for ligne in par_operateur],
    }


def exporter_ventes_csv(
    conn: sqlite3.Connection,
    *,
    debut: str = "",
    fin: str = "",
    produit_id: object = 0,
    client_id: object = 0,
    mode_paiement: str = "",
    utilisateur_id: object = 0,
) -> str:
    """Le CSV enrichi des ventes (mêmes filtres que l'analyse).

    Une ligne par vente, avec le détail des articles (« nom × quantité »),
    le téléphone du client et la référence de paiement. Séparateur
    point-virgule (tableurs francophones) ; montants entiers en unités
    mineures, sans symbole monétaire.
    """
    analyse = analyser_ventes(
        conn, debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id, limite=10_000,
    )
    cond, parametres = _filtres_ventes(
        debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
    )
    where = f" WHERE {cond}" if cond else ""
    # Les articles par vente (« nom × quantité »), dans l'ordre des lignes.
    articles_par_vente: dict[int, list[str]] = {}
    for ligne in conn.execute(
        f"""
        SELECT l.vente_id, m.nom, l.quantite
        FROM lignes_vente l
        JOIN medicaments m ON m.id = l.medicament_id
        JOIN ventes v ON v.id = l.vente_id
        {where}
        ORDER BY l.vente_id, l.id
        """,
        parametres,
    ).fetchall():
        articles_par_vente.setdefault(ligne["vente_id"], []).append(
            f"{ligne['nom']} × {ligne['quantite']}"
        )
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(
        tampon,
        fieldnames=[
            "id", "date", "facture_numero", "vendeur", "client_nom",
            "client_telephone", "produits", "nb_articles", "total_min",
            "marge_min", "mode_paiement", "reference_paiement", "statut",
        ],
        delimiter=";",
    )
    ecrivain.writeheader()
    for vente in analyse["ventes"]:
        ecrivain.writerow({
            "id": vente["id"],
            "date": vente["cree_le"],
            "facture_numero": vente["facture_numero"],
            "vendeur": vente["vendeur"],
            "client_nom": vente["client_nom"],
            "client_telephone": vente["client_telephone"],
            "produits": " | ".join(articles_par_vente.get(vente["id"], [])),
            "nb_articles": vente["nb_articles"],
            "total_min": vente["total_min"],
            "marge_min": vente["marge_min"],
            "mode_paiement": vente["mode_paiement"],
            "reference_paiement": vente["reference_paiement"],
            "statut": vente["statut"],
        })
    return tampon.getvalue()
