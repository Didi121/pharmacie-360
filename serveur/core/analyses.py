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

from . import horloge
from .ventes import MODES_PAIEMENT


class ErreurAnalyse(Exception):
    """Problème sur une demande d'analyse (filtre invalide)."""


# --- Masquage des coûts (permission « voir_prix_achat », issue #15) ----------
# Ces champs ne quittent l'API que si le compte a la permission : le comptoir
# et les comptes non autorisés ne voient ni le prix d'achat, ni les marges,
# ni la valeur du stock. La règle s'applique à tous les rôles (pas seulement
# au pharmacien) : c'est une permission, pas un test sur le rôle.
CHAMPS_COUTS: frozenset[str] = frozenset({
    "prix_achat_min", "marge_min", "marge_jour_min", "valeur_stock_achat_min",
    # Chantier K : le bloc « fiscal » d'une entrée/réception (HT, TVA, AIB, TTC
    # de la facture fournisseur) est un coût d'achat comme les autres.
    "fiscal",
})


def masquer_couts(donnees: object, *, permissions: list[str] | None = None) -> object:
    """Retire récursivement les champs de coûts d'une réponse destinée à l'API.

    Si « voir_prix_achat » figure dans les permissions du compte, la réponse
    repart telle quelle. Sinon, toute clé de CHAMPS_COUTS disparaît (dicts et
    listes parcourus récursivement) : la structure reste identique, seuls les
    montants sensibles sont absents.
    """
    if permissions and "voir_prix_achat" in permissions:
        return donnees
    if isinstance(donnees, dict):
        return {
            cle: masquer_couts(valeur)
            for cle, valeur in donnees.items()
            if cle not in CHAMPS_COUTS
        }
    if isinstance(donnees, list):
        return [masquer_couts(element) for element in donnees]
    return donnees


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
) -> tuple[str, list[object], int]:
    """Les conditions SQL partagées par les requêtes ventes, + le produit validé.

    Les conditions parlent de la table alias « v » (ventes). Les dates sont
    stockées en UTC ; le jour de filtre est celui de l'horloge Africa/Porto-Novo
    (même borne que le rapport de caisse et les statistiques). Le produit
    validé est renvoyé à part : les sommes d'une analyse filtrée par produit
    ne doivent porter que sur les LIGNES de ce produit (une vente peut
    mélanger plusieurs articles).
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
    # +60 minutes : une vente de 23 h 30 UTC est déjà le lendemain à Porto-Novo.
    modificateur = horloge.modificateur_jour_local()
    conditions: list[str] = []
    parametres: list[object] = []
    if debut:
        conditions.append("date(v.cree_le, ?) >= ?")
        parametres.extend([modificateur, debut])
    if fin:
        conditions.append("date(v.cree_le, ?) <= ?")
        parametres.extend([modificateur, fin])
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
    produit = _valider_identifiant(produit_id, "Le produit")
    if produit:
        conditions.append(
            "EXISTS (SELECT 1 FROM lignes_vente lv "
            "WHERE lv.vente_id = v.id AND lv.medicament_id = ?)"
        )
        parametres.append(produit)
    return " AND ".join(conditions), parametres, produit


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
    Avec un filtre produit, les sommes (total, marge, quantités) ne portent que
    sur les lignes de CE produit : une vente « sirop + paracétamol » filtrée sur
    le sirop ne compte pas le paracétamol.
    """
    cond, parametres, produit = _filtres_ventes(
        debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
    )
    where = f" WHERE {cond}" if cond else ""
    validees = f" WHERE v.statut = 'validee'{f' AND {cond}' if cond else ''}"
    # Les requêtes de totaux joignent les lignes de vente : quand un produit est
    # demandé, seules ses lignes comptent. Le paramètre du produit vient donc
    # AVANT ceux des conditions WHERE (ordre d'apparition dans le SQL).
    jointure_produit = " AND l.medicament_id = ?" if produit else ""
    parametres_agregats = ([produit] if produit else []) + parametres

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
               COALESCE(SUM(l.quantite * l.prix_unitaire_min), 0) AS total_min,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge_min,
               COALESCE(SUM(l.quantite), 0) AS quantites
        FROM ventes v
        JOIN lignes_vente l ON l.vente_id = v.id{jointure_produit}
        {validees}
        """,
        parametres_agregats,
    ).fetchone()

    par_mode = conn.execute(
        f"""
        SELECT v.mode_paiement, COUNT(DISTINCT v.id) AS nombre,
               COALESCE(SUM(l.quantite * l.prix_unitaire_min), 0) AS total_min
        FROM ventes v
        JOIN lignes_vente l ON l.vente_id = v.id{jointure_produit}
        {validees}
        GROUP BY v.mode_paiement
        ORDER BY total_min DESC
        """,
        parametres_agregats,
    ).fetchall()

    # Le regroupement par jour suit la même horloge que les filtres : le
    # modificateur est le premier paramètre (il apparaît dans le SELECT,
    # avant le filtre produit et les conditions WHERE).
    modificateur_jour = horloge.modificateur_jour_local()
    par_jour = conn.execute(
        f"""
        SELECT date(v.cree_le, ?) AS jour, COUNT(DISTINCT v.id) AS nombre,
               COALESCE(SUM(l.quantite * l.prix_unitaire_min), 0) AS total_min,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge_min
        FROM ventes v
        JOIN lignes_vente l ON l.vente_id = v.id{jointure_produit}
        {validees}
        GROUP BY jour
        ORDER BY jour
        """,
        (modificateur_jour, *parametres_agregats),
    ).fetchall()

    # Avec un filtre produit, ce regroupement ne doit montrer QUE ce produit
    # (les lignes des autres articles de la même vente n'y figurent pas).
    condition_produit = " AND l.medicament_id = ?" if produit else ""
    par_produit = conn.execute(
        f"""
        SELECT l.medicament_id, m.code, m.nom, SUM(l.quantite) AS quantite,
               SUM(l.quantite * l.prix_unitaire_min) AS total_min,
               SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)) AS marge_min
        FROM lignes_vente l
        JOIN ventes v ON v.id = l.vente_id
        JOIN medicaments m ON m.id = l.medicament_id
        {validees}{condition_produit}
        GROUP BY l.medicament_id
        ORDER BY quantite DESC, m.nom COLLATE NOCASE
        """,
        parametres + ([produit] if produit else []),
    ).fetchall()

    par_operateur = conn.execute(
        f"""
        SELECT v.utilisateur_id, u.nom_utilisateur AS operateur,
               COUNT(DISTINCT v.id) AS nombre,
               COALESCE(SUM(l.quantite * l.prix_unitaire_min), 0) AS total_min
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        JOIN lignes_vente l ON l.vente_id = v.id{jointure_produit}
        {validees}
        GROUP BY v.utilisateur_id
        ORDER BY total_min DESC
        """,
        parametres_agregats,
    ).fetchall()

    return {
        "ventes": [dict(ligne) for ligne in ventes_lignes],
        "totaux": dict(totaux),
        "par_mode_paiement": [dict(ligne) for ligne in par_mode],
        "par_jour": [dict(ligne) for ligne in par_jour],
        "par_produit": [dict(ligne) for ligne in par_produit],
        "par_operateur": [dict(ligne) for ligne in par_operateur],
    }


# Au-delà, l'export refuse (message clair) plutôt que de couper en silence.
LIMITE_EXPORT_VENTES = 10_000


def _proteger_csv(valeur: object) -> str:
    """Neutralise les débuts de formule (=, +, -, @) pour les tableurs.

    Un nom de client ou de produit commençant par « = », « + », « - » ou « @ »
    serait interprété comme une formule par Excel/LibreOffice à l'ouverture du
    CSV : on le préfixe d'une apostrophe pour le forcer en texte.
    """
    texte = str(valeur)
    if texte.startswith(("=", "+", "-", "@")):
        return "'" + texte
    return texte


def exporter_ventes_csv(
    conn: sqlite3.Connection,
    *,
    debut: str = "",
    fin: str = "",
    produit_id: object = 0,
    client_id: object = 0,
    mode_paiement: str = "",
    utilisateur_id: object = 0,
    voir_prix_achat: bool = True,
) -> str:
    """Le CSV enrichi des ventes (mêmes filtres que l'analyse).

    Une ligne par vente, avec le détail des articles (« nom × quantité »),
    le téléphone du client et la référence de paiement. Séparateur
    point-virgule (tableurs francophones) ; montants entiers en unités
    mineures, sans symbole monétaire. Les champs de texte sont protégés contre
    les formules de tableur ; au-delà de LIMITE_EXPORT_VENTES ventes, l'export
    REFUSE avec un message clair au lieu de couper en silence.

    Sans « voir_prix_achat » (voir_prix_achat=False), la colonne de marge est
    vide : la marge ne sort de l'API que pour les comptes autorisés.
    """
    cond, parametres, _produit = _filtres_ventes(
        debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
    )
    where = f" WHERE {cond}" if cond else ""
    nb_ventes = conn.execute(
        f"SELECT COUNT(*) AS n FROM ventes v {where}", parametres
    ).fetchone()["n"]
    if nb_ventes > LIMITE_EXPORT_VENTES:
        raise ErreurAnalyse(
            f"Export refusé : {nb_ventes} ventes correspondent aux filtres "
            f"(maximum {LIMITE_EXPORT_VENTES}). "
            "Affinez la période pour exporter en plusieurs fois."
        )
    analyse = analyser_ventes(
        conn, debut=debut, fin=fin, produit_id=produit_id, client_id=client_id,
        mode_paiement=mode_paiement, utilisateur_id=utilisateur_id,
        limite=LIMITE_EXPORT_VENTES,
    )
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
            "vendeur": _proteger_csv(vente["vendeur"]),
            "client_nom": _proteger_csv(vente["client_nom"]),
            "client_telephone": _proteger_csv(vente["client_telephone"]),
            "produits": _proteger_csv(
                " | ".join(articles_par_vente.get(vente["id"], []))
            ),
            "nb_articles": vente["nb_articles"],
            "total_min": vente["total_min"],
            "marge_min": vente["marge_min"] if voir_prix_achat else "",
            "mode_paiement": vente["mode_paiement"],
            "reference_paiement": _proteger_csv(vente["reference_paiement"]),
            "statut": vente["statut"],
        })
    return tampon.getvalue()
