"""Gestion du stock de médicaments : ajout, modification, recherche, alertes.

Toutes les fonctions reçoivent la connexion SQLite en premier paramètre et ne
dépendent d'aucune interface : elles sont donc testables telles quelles.

Depuis le chantier B, le stock vit dans la table `lots` : le stock affiché
d'un article est la SOMME des quantités de ses lots. La colonne
medicaments.stock est conservée pour compatibilité mais n'est plus la
référence (seule la migration initiale la lit).
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime

from . import config, fiscalite, formes, horloge, securite
from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurStock(Exception):
    """Problème métier sur le stock (donnée invalide, règle violée)."""


class MedicamentIntrouvable(ErreurStock):
    """Le médicament demandé n'existe pas."""


# Règle du chantier B : un lot ne se sert plus à 30 jours ou moins de sa
# péremption (en plus du lot déjà périmé), jour de référence = horloge
# Africa/Porto-Novo. La règle vit dans la sortie de stock partagée
# (sortir_lots_fefo) : web et terminal passent tous les deux par elle.
SEUIL_SORTIE_JOURS = 30


# Les champs qu'on a le droit de modifier via modifier_medicament().
CHAMPS_MODIFIABLES = frozenset({
    "code", "nom", "dosage", "forme", "prix_achat_min", "prix_vente_min",
    "seuil_alerte", "fournisseur_id", "numero_lot", "date_peremption",
    "liste", "tva_taux", "dci",
})


# Le stock affiché : la somme des quantités des lots de l'article.
# L'alias intérieur « lots_ » évite tout conflit avec les jointures des requêtes
# qui l'utilisent (suggestions, statistiques…).
_MODELE_STOCK_LOTS = (
    "COALESCE((SELECT SUM(lots_.quantite) FROM lots lots_ "
    "WHERE lots_.medicament_id = {alias}.id), 0)"
)


def _stock_lots(alias: str = "medicaments") -> str:
    """L'expression SQL du stock calculé d'un article (somme de ses lots)."""
    return _MODELE_STOCK_LOTS.format(alias=alias)


def _medicament_affiche(ligne: sqlite3.Row) -> dict:
    """Une fiche article lue avec « stock_lots » : « stock » devient la somme des lots."""
    medicament = dict(ligne)
    medicament["stock"] = medicament.pop("stock_lots")
    return medicament


def _stock_total(conn: sqlite3.Connection, medicament_id: int) -> int:
    """La quantité totale en stock d'un article (somme de ses lots)."""
    ligne = conn.execute(
        "SELECT COALESCE(SUM(quantite), 0) AS total FROM lots WHERE medicament_id = ?",
        (medicament_id,),
    ).fetchone()
    return ligne["total"]


def prix_public(prix_achat_min: int) -> int:
    """Prix public de vente : arrondi au franc du prix d'achat × 1,31.

    Calcul entier : (achat × 131 + 50) // 100. Un achat à 0 FCFA reste à 0.
    """
    if prix_achat_min <= 0:
        return 0
    numerateur = config.COEFFICIENT_PRIX_PUBLIC_NUMERATEUR
    denominateur = config.COEFFICIENT_PRIX_PUBLIC_DENOMINATEUR
    return (prix_achat_min * numerateur + denominateur // 2) // denominateur


def _entier_positif(valeur: object, libelle: str) -> int:
    """Refuse tout ce qui n'est pas un entier positif ou nul (les booléens inclus)."""
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        raise ErreurStock(f"{libelle} doit être un entier positif ou nul.")
    return valeur


def _taux_tva(valeur: object) -> int:
    """Le taux de TVA du produit en % (chantier G) : -1 = exonéré, ou un taux
    explicite entre 1 et 100. Vide = -1 (le défaut d'un médicament neuf).
    0 n'a plus aucun sens : refusé avec un message clair."""
    if valeur in (None, ""):
        return -1
    if (
        isinstance(valeur, bool)
        or not isinstance(valeur, int)
        or not (-1 <= valeur <= 100)
        or valeur == 0
    ):
        raise ErreurStock(
            "Le taux de TVA doit être -1 (exonéré) ou un taux explicite entre 1 et 100."
        )
    return valeur


def _valider_date(texte: str) -> str:
    """Normalise une date AAAA-MM-JJ (vide accepté : péremption inconnue)."""
    texte = str(texte).strip()
    if not texte:
        return ""
    try:
        datetime.strptime(texte, "%Y-%m-%d")
    except ValueError as exc:
        raise ErreurStock("La date de péremption doit être au format AAAA-MM-JJ.") from exc
    return texte


def _normaliser_fournisseur(valeur: object) -> int | None:
    if valeur in (None, "", 0):
        return None
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur <= 0:
        raise ErreurStock("Le fournisseur doit être un identifiant valide.")
    return valeur


def _valider_liste(valeur: object) -> str:
    """La classification réglementaire : vide, « 1 » (ordonnance), « 2 » (libre)
    ou « stupéfiants » (registre obligatoire) — rien d'autre."""
    liste = str(valeur or "").strip().lower()
    if liste not in ("", "1", "2", "stupéfiants"):
        raise ErreurStock(
            "La liste doit être vide, « 1 », « 2 » ou « stupéfiants »."
        )
    return liste


def valider_medicament(
    code: str,
    nom: str,
    prix_achat_min: object,
    prix_vente_min: object,
    stock: object,
    seuil_alerte: object,
    numero_lot: str = "",
    date_peremption: str = "",
    fournisseur_id: object = None,
    liste: str = "",
    tva_taux: object = -1,
    dci: str = "",
) -> dict:
    """Vérifie les champs d'un médicament et renvoie les valeurs normalisées."""
    if not str(code).strip():
        raise ErreurStock("Le code est obligatoire.")
    if not str(nom).strip():
        raise ErreurStock("Le nom est obligatoire.")
    achat = _entier_positif(prix_achat_min, "Le prix d'achat")
    vente = _entier_positif(prix_vente_min, "Le prix de vente")
    if vente == 0 and achat > 0:
        vente = prix_public(achat)
    return {
        "code": str(code).strip(),
        "nom": str(nom).strip(),
        "prix_achat_min": achat,
        "prix_vente_min": vente,
        "stock": _entier_positif(stock, "Le stock"),
        "seuil_alerte": _entier_positif(seuil_alerte, "Le seuil d'alerte"),
        "numero_lot": str(numero_lot).strip(),
        "date_peremption": _valider_date(date_peremption),
        "fournisseur_id": _normaliser_fournisseur(fournisseur_id),
        "liste": _valider_liste(liste),
        "tva_taux": _taux_tva(tva_taux),
        "dci": str(dci).strip(),
    }


# --- Lecture --------------------------------------------------------------

def obtenir_medicament(conn: sqlite3.Connection, medicament_id: int) -> dict:
    """Renvoie le médicament, ou lève MedicamentIntrouvable.

    « stock » est la somme des quantités de ses lots (table `lots`) ;
    « fournisseur_nom » vient du fournisseur rattaché (vide sinon).
    """
    ligne = conn.execute(
        f"""
        SELECT medicaments.*, fournisseurs.nom AS fournisseur_nom,
               {_stock_lots()} AS stock_lots
        FROM medicaments
        LEFT JOIN fournisseurs ON fournisseurs.id = medicaments.fournisseur_id
        WHERE medicaments.id = ?
        """,
        (medicament_id,),
    ).fetchone()
    if ligne is None:
        raise MedicamentIntrouvable(f"Aucun médicament avec l'identifiant {medicament_id}.")
    return _medicament_affiche(ligne)


def _fts_disponible(conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicaments_fts'"
        ).fetchone()
        is not None
    )


def _preparer_requete_fts(terme: str) -> str:
    """Construit une expression MATCH sûre (préfixe par segment alphanumérique)."""
    segments = re.findall(r"[\w\u00c0-\u024f]+", terme, flags=re.UNICODE)
    if not segments:
        return ""
    parties: list[str] = []
    for segment in segments:
        echappe = segment.replace('"', '""')
        parties.append(f'"{echappe}"*')
    return " AND ".join(parties)


def lister_medicaments_choix(conn: sqlite3.Connection) -> list[dict]:
    """Identifiant + nom uniquement : menus déroulants (filtres, pas de jointure lots)."""
    return [
        {"id": ligne["id"], "nom": ligne["nom"]}
        for ligne in conn.execute(
            "SELECT id, nom FROM medicaments ORDER BY nom COLLATE NOCASE"
        ).fetchall()
    ]


def lister_medicaments(
    conn: sqlite3.Connection,
    *,
    recherche: str = "",
    en_alerte: bool = False,
    limite: int = 0,
) -> list[dict]:
    """Liste les médicaments, avec recherche facultative (nom, code, dosage, forme)
    et filtre facultatif sur les alertes (stock <= seuil). Tri par nom.

    `limite` borne le nombre de fiches renvoyées (0 = tout) : les écrans de
    saisie ne doivent jamais charger les 12 000 articles d'un coup.

    Chaque fiche porte aussi « fournisseur_nom » (nom du fournisseur rattaché,
    vide sans fournisseur) — les colonnes sont qualifiées car la jointure
    fournisseurs possède aussi un « nom ».
    """
    terme = recherche.strip()
    conditions: list[str] = []
    parametres: list[object] = []
    jointure_fts = False
    if terme:
        expression_fts = _preparer_requete_fts(terme)
        if expression_fts and _fts_disponible(conn):
            jointure_fts = True
            conditions.append("medicaments_fts MATCH ?")
            parametres.append(expression_fts)
        else:
            motif = f"%{terme}%"
            conditions.append(
                "(medicaments.nom LIKE ? OR medicaments.code LIKE ? OR "
                "medicaments.dosage LIKE ? OR medicaments.forme LIKE ? OR medicaments.dci LIKE ?)"
            )
            parametres.extend([motif, motif, motif, motif, motif])
    if en_alerte:
        conditions.append(f"{_stock_lots()} <= medicaments.seuil_alerte")
    requete = (
        f"SELECT medicaments.*, fournisseurs.nom AS fournisseur_nom, "
        f"{_stock_lots()} AS stock_lots "
        "FROM medicaments "
    )
    if jointure_fts:
        requete += "INNER JOIN medicaments_fts ON medicaments_fts.rowid = medicaments.id "
    requete += "LEFT JOIN fournisseurs ON fournisseurs.id = medicaments.fournisseur_id"
    if conditions:
        requete += " WHERE " + " AND ".join(conditions)
    requete += " ORDER BY medicaments.nom COLLATE NOCASE"
    if limite and limite > 0:
        requete += " LIMIT ?"
        parametres.append(int(limite))
    lignes = list(conn.execute(requete, parametres))
    # FTS ne gère pas les sous-chaînes (« céta » dans Paracétamol) : repli LIKE.
    if terme and jointure_fts and not lignes:
        conditions = []
        parametres = []
        motif = f"%{terme}%"
        conditions.append(
            "(medicaments.nom LIKE ? OR medicaments.code LIKE ? OR "
            "medicaments.dosage LIKE ? OR medicaments.forme LIKE ? OR medicaments.dci LIKE ?)"
        )
        parametres.extend([motif, motif, motif, motif, motif])
        if en_alerte:
            conditions.append(f"{_stock_lots()} <= medicaments.seuil_alerte")
        requete = (
            f"SELECT medicaments.*, fournisseurs.nom AS fournisseur_nom, "
            f"{_stock_lots()} AS stock_lots "
            "FROM medicaments "
            "LEFT JOIN fournisseurs ON fournisseurs.id = medicaments.fournisseur_id"
        )
        requete += " WHERE " + " AND ".join(conditions)
        requete += " ORDER BY medicaments.nom COLLATE NOCASE"
        if limite and limite > 0:
            requete += " LIMIT ?"
            parametres.append(int(limite))
        lignes = list(conn.execute(requete, parametres))
    return [_medicament_affiche(ligne) for ligne in lignes]


def lister_alertes(conn: sqlite3.Connection) -> list[dict]:
    """Les médicaments dont le stock est au seuil d'alerte ou en dessous."""
    return lister_medicaments(conn, en_alerte=True)


def lister_peremptions(conn: sqlite3.Connection, *, horizon_jours: int = 180) -> list[dict]:
    """Les lots périmés ou proches de la péremption (horizon en jours, 180 par défaut).

    Chaque ligne est un LOT (avec sa quantité propre) ; « stock » reste le
    stock total de l'article, comme partout ailleurs. Le tableau de bord suit
    ainsi les péremptions à venir jusqu'à 6 mois (180 jours) avant la date,
    avec le lot concerné.
    """
    # Comparaison en texte ISO (AAAA-MM-JJ) sur le jour local de Porto-Novo.
    jour = horloge.date_porto_novo()
    lignes = conn.execute(
        f"""
        SELECT m.id, m.nom, m.code, m.dosage, m.forme, m.seuil_alerte,
               l.numero_lot, l.date_peremption, l.quantite,
               {_stock_lots('m')} AS stock_lots,
               julianday(l.date_peremption) - julianday(?) AS jours_restants
        FROM lots l
        JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.quantite > 0
          AND l.date_peremption != ''
          AND l.date_peremption <= date(?, ?)
        ORDER BY l.date_peremption, m.nom COLLATE NOCASE
        """,
        (jour, jour, f"+{horizon_jours} days"),
    ).fetchall()
    return [_medicament_affiche(ligne) for ligne in lignes]


def valeur_stock_achat(conn: sqlite3.Connection) -> int:
    """La valeur totale du stock au prix d'achat courant, en unités mineures.

    Chaque unité en lot est valorisée au prix d'achat courant de l'article
    (prix_achat_min) : c'est la même référence que les marges, qui figent ce
    prix au moment de la vente. Le prix d'achat propre du lot
    (lots.prix_achat_min) reste disponible pour la traçabilité.
    """
    ligne = conn.execute(
        """
        SELECT COALESCE(SUM(l.quantite * m.prix_achat_min), 0) AS total
        FROM lots l JOIN medicaments m ON m.id = l.medicament_id
        """
    ).fetchone()
    return ligne["total"]


# --- Lots ----------------------------------------------------------------

def _lots_fefo(conn: sqlite3.Connection, medicament_id: int, *, seulement_disponibles: bool) -> list[dict]:
    """Les lots d'un article, du plus proche de la péremption au plus lointain.

    Les lots sans date de péremption connue passent en dernier (on ne sait pas
    quand ils périment) ; à date égale, le lot le plus ancien d'abord.
    """
    requete = """
        SELECT id, numero_lot, date_peremption, quantite, prix_achat_min
        FROM lots
        WHERE medicament_id = ?
    """
    if seulement_disponibles:
        requete += " AND quantite > 0"
    requete += " ORDER BY (date_peremption = '') ASC, date_peremption ASC, id ASC"
    return [dict(ligne) for ligne in conn.execute(requete, (medicament_id,))]


def lister_lots(conn: sqlite3.Connection, medicament_id: int) -> list[dict]:
    """Les lots d'un article (traçabilité), du plus proche de la péremption au plus lointain."""
    obtenir_medicament(conn, medicament_id)  # vérifie que l'article existe
    lignes = conn.execute(
        """
        SELECT l.id, l.medicament_id, l.numero_lot, l.date_peremption, l.quantite,
               l.prix_achat_min, l.cree_le, m.nom, m.code
        FROM lots l JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.medicament_id = ?
        ORDER BY (l.date_peremption = '') ASC, l.date_peremption ASC, l.id ASC
        """,
        (medicament_id,),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def trouver_ou_creer_lot(
    conn: sqlite3.Connection,
    medicament_id: int,
    numero_lot: str,
    date_peremption: str,
    prix_achat_min: int = 0,
) -> int:
    """Le lot existant (même numéro, même péremption) ou un nouveau lot.

    Deux réceptions du même lot s'additionnent dans la même ligne ; un numéro
    de lot différent (ou une autre péremption) crée bien un lot distinct.
    """
    ligne = conn.execute(
        "SELECT id FROM lots WHERE medicament_id = ? AND numero_lot = ? AND date_peremption = ?",
        (medicament_id, numero_lot, date_peremption),
    ).fetchone()
    if ligne is not None:
        return ligne["id"]
    try:
        curseur = conn.execute(
            """
            INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
            VALUES (?, ?, ?, 0, ?)
            """,
            (medicament_id, numero_lot, date_peremption, prix_achat_min),
        )
    except sqlite3.IntegrityError:
        existant = conn.execute(
            "SELECT id FROM lots WHERE medicament_id = ? AND numero_lot = ? AND date_peremption = ?",
            (medicament_id, numero_lot, date_peremption),
        ).fetchone()
        if existant is None:
            raise ErreurStock("Impossible de créer le lot.")
        return existant["id"]
    identifiant = curseur.lastrowid
    if identifiant is None:
        raise ErreurStock("Impossible de créer le lot.")
    return int(identifiant)


def _appliquer_ecart_lots(conn: sqlite3.Connection, medicament_id: int, ecart: int) -> list[str]:
    """Porte un écart (compté - théorique) sur les lots d'un article.

    Ordre FEFO dans les deux sens : un écart positif s'ajoute au lot qui périme
    en premier (un lot est créé s'il n'en existe aucun) ; un écart négatif
    retire d'abord des lots qui périment en premier. Les lots vidés sont
    supprimés (le stock affiché reste la somme des lots restants).

    Renvoie les numéros des lots concernés ("" = lot créé sans numéro), pour
    journaliser la traçabilité demandée par le chantier B.
    """
    if ecart == 0:
        return []
    if ecart > 0:
        lots = _lots_fefo(conn, medicament_id, seulement_disponibles=False)
        if not lots:
            medicament = conn.execute(
                "SELECT prix_achat_min FROM medicaments WHERE id = ?", (medicament_id,)
            ).fetchone()
            conn.execute(
                """
                INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
                VALUES (?, '', '', ?, ?)
                """,
                (medicament_id, ecart, medicament["prix_achat_min"]),
            )
            return [""]
        conn.execute(
            "UPDATE lots SET quantite = quantite + ? WHERE id = ?",
            (ecart, lots[0]["id"]),
        )
        return [lots[0]["numero_lot"]]
    a_retirer = -ecart
    touches: list[str] = []
    for lot in _lots_fefo(conn, medicament_id, seulement_disponibles=True):
        if a_retirer <= 0:
            break
        pris = min(lot["quantite"], a_retirer)
        conn.execute(
            "UPDATE lots SET quantite = quantite - ? WHERE id = ?",
            (pris, lot["id"]),
        )
        touches.append(lot["numero_lot"])
        a_retirer -= pris
    if a_retirer > 0:
        raise ErreurStock("Le stock total des lots est inférieur à l'ajustement demandé.")
    conn.execute(
        "DELETE FROM lots WHERE medicament_id = ? AND quantite = 0", (medicament_id,)
    )
    return touches


def _verifier_peremption_servable(lot: dict, nom: str) -> None:
    """Refuse de servir un lot périmé, ou à SEUIL_SORTIE_JOURS jours ou moins de sa péremption.

    Jour de référence : l'horloge Africa/Porto-Novo (jour local de caisse).
    Les lots sans date de péremption connue ne sont jamais refusés.
    """
    if not lot["date_peremption"]:
        return
    aujourd_hui = horloge.date_porto_novo()
    if lot["date_peremption"] <= aujourd_hui:
        raise ErreurStock(
            f"Lot {lot['numero_lot']} de « {nom} » périmé (péremption "
            f"{lot['date_peremption']}) : écartez-le par un inventaire avant de vendre."
        )
    jours_restants = (
        date.fromisoformat(lot["date_peremption"]) - date.fromisoformat(aujourd_hui)
    ).days
    if jours_restants <= SEUIL_SORTIE_JOURS:
        raise ErreurStock(
            f"Lot {lot['numero_lot']} de « {nom} » : péremption le "
            f"{lot['date_peremption']}, dans {jours_restants} jour(s) — vente refusée "
            f"à {SEUIL_SORTIE_JOURS} jours ou moins de la péremption."
        )


def sortir_lots_fefo(
    conn: sqlite3.Connection,
    medicament_id: int,
    quantite: int,
    *,
    nom: str,
) -> list[dict]:
    """Retire une quantité des lots d'un article, du lot qui périme en premier (FEFO).

    Refuse de servir un lot périmé ou dont la péremption est à
    SEUIL_SORTIE_JOURS jours ou moins (horloge Africa/Porto-Novo) : la vente
    est refusée tant que le lot n'a pas été écarté par un inventaire. Chaque
    écriture est gardée (quantite >= ?) : le total ne peut jamais devenir
    négatif.

    Renvoie les lots réellement consommés
    ({"lot_id", "numero_lot", "date_peremption", "quantite"}) pour que
    l'appelant journalise la traçabilité (numéros de lot concernés) et, pour
    les produits contrôlés, recopie l'identité complète du lot dans le
    registre officiel.
    """
    lots = _lots_fefo(conn, medicament_id, seulement_disponibles=True)
    total = sum(lot["quantite"] for lot in lots)
    restant = quantite
    consommes: list[dict] = []
    for lot in lots:
        if restant <= 0:
            break
        _verifier_peremption_servable(lot, nom)
        pris = min(lot["quantite"], restant)
        curseur = conn.execute(
            "UPDATE lots SET quantite = quantite - ? WHERE id = ? AND quantite >= ?",
            (pris, lot["id"], pris),
        )
        if curseur.rowcount != 1:
            raise ErreurStock(
                f"Stock insuffisant pour « {nom} » : {total} disponible(s)."
            )
        consommes.append({
            "lot_id": lot["id"],
            "numero_lot": lot["numero_lot"],
            "date_peremption": lot["date_peremption"],
            "quantite": pris,
        })
        restant -= pris
    if restant > 0:
        raise ErreurStock(f"Stock insuffisant pour « {nom} » : {total} disponible(s).")
    conn.execute(
        "DELETE FROM lots WHERE medicament_id = ? AND quantite = 0", (medicament_id,)
    )
    return consommes


def restaurer_lot_fefo(conn: sqlite3.Connection, medicament_id: int, quantite: int, *, vente_id: int) -> None:
    """Remet une quantité annulée dans le lot qui périme en premier.

    L'historique des ventes fige les prix, pas les lots : sans trace du lot
    d'origine de la ligne, le retour se fait sur le lot le plus proche de la
    péremption — les unités remises sortiront en premier (choix conservateur :
    la péremption n'est jamais sous-estimée). S'il ne reste aucun lot, un lot
    de retour est créé.
    """
    lots = _lots_fefo(conn, medicament_id, seulement_disponibles=True)
    if lots:
        conn.execute(
            "UPDATE lots SET quantite = quantite + ? WHERE id = ?",
            (quantite, lots[0]["id"]),
        )
        return
    medicament = conn.execute(
        "SELECT prix_achat_min FROM medicaments WHERE id = ?", (medicament_id,)
    ).fetchone()
    conn.execute(
        """
        INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
        VALUES (?, ?, '', ?, ?)
        """,
        (medicament_id, f"RETOUR-{vente_id}", quantite, medicament["prix_achat_min"]),
    )


# --- Écriture -------------------------------------------------------------

def ajouter_medicament(
    conn: sqlite3.Connection,
    *,
    code: str,
    nom: str,
    dosage: str = "",
    forme: str = "",
    prix_achat_min: object = 0,
    prix_vente_min: object = 0,
    stock: object = 0,
    seuil_alerte: object = 5,
    fournisseur_id: object = None,
    numero_lot: str = "",
    date_peremption: str = "",
    liste: str = "",
    tva_taux: object = -1,
    dci: str = "",
    utilisateur_id: int | None = None,
) -> int:
    """Ajoute un médicament et renvoie son identifiant.

    Le défaut du taux de TVA est -1 (exonéré) : un médicament neuf n'est taxé
    qu'après la saisie d'un taux explicite (18, 5, …).
    """
    valeurs = valider_medicament(
        code, nom, prix_achat_min, prix_vente_min, stock, seuil_alerte,
        numero_lot=numero_lot, date_peremption=date_peremption,
        fournisseur_id=fournisseur_id, liste=liste,
        tva_taux=tva_taux, dci=dci,
    )
    try:
        with transaction(conn):
            curseur = conn.execute(
                """
                INSERT INTO medicaments
                    (code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock, seuil_alerte,
                     fournisseur_id, numero_lot, date_peremption, liste, tva_taux, dci)
                VALUES
                    (:code, :nom, :dosage, :forme, :prix_achat_min, :prix_vente_min, :stock, :seuil_alerte,
                     :fournisseur_id, :numero_lot, :date_peremption, :liste, :tva_taux, :dci)
                """,
                {**valeurs, "dosage": str(dosage).strip(), "forme": str(forme).strip()},
            )
            formes.assurer_forme(conn, str(forme).strip())
            # Le stock initial vit dans un lot (lot d'ouverture) : le stock
            # affiché est la somme des lots, y compris pour un nouvel article.
            if valeurs["stock"] > 0:
                conn.execute(
                    """
                    INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        curseur.lastrowid,
                        valeurs["numero_lot"] or "OUVERTURE",
                        valeurs["date_peremption"],
                        valeurs["stock"],
                        valeurs["prix_achat_min"],
                    ),
                )
            journaliser_sans_commit(
                conn, utilisateur_id, "ajout_medicament",
                f"Ajout de « {valeurs['nom']} » ({valeurs['code']})",
            )
        return curseur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ErreurStock(f"Le code « {valeurs['code']} » est déjà utilisé.") from exc


def modifier_medicament(
    conn: sqlite3.Connection,
    medicament_id: int,
    *,
    utilisateur_id: int | None = None,
    **champs: object,
) -> dict:
    """Modifie uniquement les champs fournis ; renvoie le médicament à jour."""
    if "stock" in champs:
        raise ErreurStock(
            "Le stock ne se règle que par l'inventaire, une entrée ou une vente."
        )
    inconnus = set(champs) - CHAMPS_MODIFIABLES
    if inconnus:
        raise ErreurStock(f"Champ(s) inconnu(s) : {', '.join(sorted(inconnus))}.")
    if not champs:
        raise ErreurStock("Aucun champ à modifier.")
    medicament = obtenir_medicament(conn, medicament_id)
    fusion = {**medicament, **champs}
    # Un nouvel achat sans prix de vente saisi recalcule le prix public (× 1,31).
    if "prix_achat_min" in champs and "prix_vente_min" not in champs:
        fusion["prix_vente_min"] = 0
    valeurs = valider_medicament(
        fusion["code"], fusion["nom"], fusion["prix_achat_min"],
        fusion["prix_vente_min"], _stock_total(conn, medicament_id), fusion["seuil_alerte"],
        numero_lot=fusion.get("numero_lot", ""),
        date_peremption=fusion.get("date_peremption", ""),
        fournisseur_id=fusion.get("fournisseur_id"),
        liste=fusion.get("liste", ""),
        tva_taux=fusion.get("tva_taux", -1),
        dci=fusion.get("dci", ""),
    )
    # Suivi des prix : tout changement d'achat ou de vente est journalisé (ancien → nouveau).
    changements = []
    if "prix_vente_min" in champs and champs["prix_vente_min"] != medicament["prix_vente_min"]:
        changements.append(f"prix de vente : {medicament['prix_vente_min']} → {champs['prix_vente_min']}")
    if "prix_achat_min" in champs and champs["prix_achat_min"] != medicament["prix_achat_min"]:
        changements.append(f"prix d'achat : {medicament['prix_achat_min']} → {champs['prix_achat_min']}")
    if (
        "prix_vente_min" not in champs
        and valeurs["prix_vente_min"] != medicament["prix_vente_min"]
    ):
        changements.append(
            f"prix de vente : {medicament['prix_vente_min']} → {valeurs['prix_vente_min']}"
        )
    fusion.update(valeurs)
    assignments = ", ".join(f"{champ} = :{champ}" for champ in CHAMPS_MODIFIABLES)
    with transaction(conn):
        conn.execute(
            f"UPDATE medicaments SET {assignments}, modifie_le = datetime('now') WHERE id = :id",
            {**{champ: fusion[champ] for champ in CHAMPS_MODIFIABLES}, "id": medicament_id},
        )
        if "forme" in champs:
            formes.assurer_forme(conn, str(fusion.get("forme") or ""))
        details = f"Modification de « {medicament['nom']} »"
        if changements:
            details += " (" + "; ".join(changements) + ")"
        journaliser_sans_commit(
            conn, utilisateur_id, "modification_medicament", details,
        )
    return obtenir_medicament(conn, medicament_id)


def supprimer_medicament(
    conn: sqlite3.Connection,
    medicament_id: int,
    *,
    utilisateur_id: int | None = None,
) -> None:
    """Supprime un médicament. Refuse s'il a déjà été vendu (l'historique est protégé)."""
    medicament = obtenir_medicament(conn, medicament_id)
    try:
        with transaction(conn):
            # Les lots partent avec l'article (sinon la clé étrangère refuserait).
            conn.execute("DELETE FROM lots WHERE medicament_id = ?", (medicament_id,))
            conn.execute("DELETE FROM medicaments WHERE id = ?", (medicament_id,))
            journaliser_sans_commit(
                conn, utilisateur_id, "suppression_medicament",
                f"Suppression de « {medicament['nom']} » ({medicament['code']})",
            )
    except sqlite3.IntegrityError as exc:
        raise ErreurStock(
            f"Impossible de supprimer « {medicament['nom']} » : "
            "il a déjà des ventes enregistrées (l'historique doit rester intact)."
        ) from exc


def reapprovisionner(
    conn: sqlite3.Connection,
    medicament_id: int,
    quantite: int,
    *,
    utilisateur_id: int | None = None,
    numero_lot: str = "",
    date_peremption: str = "",
    fournisseur_id: object = None,
    tva_taux: object = -1,
    dci: str = "",
    prix_achat_min: object = None,
    prix_vente_min: object = None,
    montant_ht_min: object = None,
    tva_ligne: object = None,
    appliquer_prix_achat: bool = True,
) -> dict:
    """Ajoute du stock à un médicament (entrée directe) et renvoie l'article à jour.

    La quantité reçue va dans un LOT : numéro de lot et date de péremption
    sont obligatoires. Chaque entrée est journalisée avec sa traçabilité.

    Chantier K (issue #33), en UNE seule validation :
    - prix_achat_min (facultatif) : s'il est saisi, il met à jour le prix
      d'achat du produit ET le prix_achat_min du lot reçu ;
    - prix_vente_min (facultatif, prix public) : s'il est saisi, cette valeur
      exacte est conservée ; vide avec un achat saisi → le serveur calcule
      achat × 1,31 (arrondi au franc) ; sans achat → rien ne change ;
    - montant_ht_min (facultatif) : le HT de la ligne ; s'il est vide, le
      serveur calcule quantité × prix d'achat appliqué ;
    - l'AIB (acompte sur impôt) et la TVA sont calculés et ENREGISTRÉS dans la
      même transaction (table factures_fournisseurs), puis renvoyés sous la clé
      « fiscal » ;
    - tva_ligne (facultatif, chantier P) : None = taux du produit, -1 = exonéré
      pour cette ligne, 1..100 = taux explicite. Ne modifie JAMAIS le produit.

    appliquer_prix_achat=False (compte sans la permission « voir_prix_achat ») :
    l'entrée reste possible (quantité, lot, péremption, prix public) mais le
    prix d'achat et le montant HT envoyés sont ignorés : les prix d'achat ne
    bougent pas, le HT est calculé à partir du prix d'achat existant.
    """
    if isinstance(quantite, bool) or not isinstance(quantite, int) or quantite <= 0:
        raise ErreurStock("La quantité à réapprovisionner doit être un entier strictement positif.")
    medicament = obtenir_medicament(conn, medicament_id)
    lot = str(numero_lot).strip()
    if not lot:
        raise ErreurStock("Le numéro de lot est obligatoire à l'entrée en stock.")
    if not str(date_peremption).strip():
        raise ErreurStock("La date de péremption est obligatoire à l'entrée en stock.")
    peremption = _valider_date(date_peremption)
    fournisseur = None
    if fournisseur_id not in (None, "", 0):
        fournisseur = _normaliser_fournisseur(fournisseur_id)
    # Prix facultatifs : None = « ne pas toucher », une valeur = à appliquer.
    if prix_achat_min is not None:
        prix_achat_min = _entier_positif(prix_achat_min, "Le prix d'achat")
    if prix_vente_min is not None:
        prix_vente_min = _entier_positif(prix_vente_min, "Le prix de vente")
    if montant_ht_min is not None:
        montant_ht_min = _entier_positif(montant_ht_min, "Le montant HT")
    if not appliquer_prix_achat:
        # Sans la permission « voir_prix_achat », les coûts envoyés sont ignorés :
        # l'entrée se fait quand même, les prix d'achat ne bougent pas.
        prix_achat_min = None
        montant_ht_min = None
    try:
        tva_effective, libelle_tva = fiscalite.resoudre_tva_ligne(
            medicament["tva_taux"],
            None if tva_ligne is None else int(tva_ligne),
        )
    except (TypeError, ValueError) as exc:
        raise ErreurStock(str(exc)) from exc
    # Prix appliqués à la ligne : l'achat saisi (ou l'existant), et la vente
    # saisie — sinon recalculée × 1,31 si un achat est saisi — sinon l'existante.
    achat_final = medicament["prix_achat_min"] if prix_achat_min is None else prix_achat_min
    if prix_vente_min is not None:
        vente_final = prix_vente_min
    elif prix_achat_min is not None:
        vente_final = prix_public(achat_final)
    else:
        vente_final = medicament["prix_vente_min"]
    with transaction(conn, immediate=True):
        # L'ancien stock est relu DANS la transaction (verrou déjà pris) : la
        # valeur journalisée (avant) est bien celle qui précède l'entrée.
        avant = _stock_total(conn, medicament_id)
        lot_id = trouver_ou_creer_lot(
            conn, medicament_id, lot, peremption,
            prix_achat_min=achat_final,
        )
        conn.execute(
            "UPDATE lots SET quantite = quantite + ?, prix_achat_min = ? WHERE id = ?",
            (quantite, achat_final, lot_id),
        )
        # Les prix ne sont réécrits que s'ils ont été saisis (ou recalculés) :
        # une entrée sans prix ne modifie pas la fiche produit.
        if prix_achat_min is not None or prix_vente_min is not None:
            conn.execute(
                "UPDATE medicaments SET prix_achat_min = ?, prix_vente_min = ? WHERE id = ?",
                (achat_final, vente_final, medicament_id),
            )
        conn.execute(
            """
            UPDATE medicaments SET numero_lot = ?, date_peremption = ?,
                   fournisseur_id = COALESCE(?, fournisseur_id),
                   modifie_le = datetime('now')
            WHERE id = ?
            """,
            (lot, peremption, fournisseur, medicament_id),
        )
        apres = avant + quantite
        # Facture fournisseur : HT saisi ou calculé (quantité × achat appliqué),
        # puis TVA, AIB et TTC — le tout enregistré dans la même transaction.
        montant_ht = quantite * achat_final if montant_ht_min is None else montant_ht_min
        fournisseur_facture = fournisseur if fournisseur is not None else medicament["fournisseur_id"]
        facture_id = fiscalite.creer_facture_sans_commit(
            conn, commande_id=None, fournisseur_id=fournisseur_facture,
            utilisateur_id=utilisateur_id,
        )
        montants = fiscalite.enregistrer_ligne_facture_sans_commit(
            conn, facture_id=facture_id, medicament_id=medicament_id,
            quantite=quantite, prix_achat_min=achat_final,
            tva_taux_produit=tva_effective, montant_ht_min=montant_ht,
            ifu_actif=fiscalite.ifu_fournisseur_connu(conn, fournisseur_facture),
        )
        fiscalite.cloturer_facture_sans_commit(conn, facture_id, [montants])
        # Le journal porte l'entrée de stock (avant/apres), les changements de
        # prix (ancien → nouveau) et les montants fiscaux de la facture.
        details = f"+{quantite} pour « {medicament['nom']} » (stock {avant} → {apres})"
        if lot:
            details += f" (lot {lot})"
        if peremption:
            details += f" (péremption {peremption})"
        if fournisseur is not None:
            details += f" (fournisseur n°{fournisseur})"
        changements = []
        if prix_achat_min is not None and prix_achat_min != medicament["prix_achat_min"]:
            changements.append(
                f"prix d'achat : {medicament['prix_achat_min']} → {achat_final}"
            )
        if vente_final != medicament["prix_vente_min"]:
            changements.append(
                f"prix de vente : {medicament['prix_vente_min']} → {vente_final}"
            )
        if tva_ligne is not None:
            changements.append(f"TVA ligne : {libelle_tva}")
        if changements:
            details += " (" + "; ".join(changements) + ")"
        if montant_ht > 0:
            details += (
                f" — facture fournisseur : HT {montants['montant_ht_min']}, "
                f"TVA {montants['tva_min']}, AIB {montants['aib_min']}, "
                f"TTC {montants['ttc_min']}"
            )
        journaliser_sans_commit(
            conn, utilisateur_id, "reapprovisionnement", details,
            avant=avant, apres=apres,
        )
    resultat = obtenir_medicament(conn, medicament_id)
    resultat["fiscal"] = montants
    return resultat


def enregistrer_inventaire(
    conn: sqlite3.Connection,
    ajustements: list[dict],
    *,
    utilisateur_id: int | None = None,
    autorise_controles: bool | None = None,
) -> dict:
    """Enregistre le comptage d'un inventaire EN BROUILLON : rien n'est appliqué au stock.

    ajustements : liste de {"medicament_id": int, "stock_reel": int}.
    La saisie n'a AUCUN effet sur le stock : seule valider_inventaire() (compte
    avec la permission « inventaire ») applique ensuite les quantités comptées.
    Les écarts renvoyés sont indicatifs (compté - théorique au moment de la
    saisie) pour l'affichage ; ceux réellement appliqués sont calculés et
    journalisés à la validation. Une ligne de stupéfiants (liste =
    « stupéfiants ») est refusée sans la permission « gerer_produits_controles ».
    """
    if not ajustements:
        raise ErreurStock("L'inventaire est vide.")
    if autorise_controles is None:
        autorise_controles = (
            utilisateur_id is not None
            and "gerer_produits_controles"
            in securite.permissions_utilisateur(conn, utilisateur_id)
        )
    with transaction(conn):
        curseur = conn.execute(
            "INSERT INTO inventaires (utilisateur_id) VALUES (?)",
            (utilisateur_id,),
        )
        inventaire_id = curseur.lastrowid
        lignes: list[dict] = []
        for ajustement in ajustements:
            try:
                medicament_id = int(ajustement["medicament_id"])
                stock_reel = int(ajustement["stock_reel"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ErreurStock(
                    "Chaque ligne doit contenir medicament_id et stock_reel (entiers)."
                ) from exc
            if isinstance(stock_reel, bool) or stock_reel < 0:
                raise ErreurStock("Le stock compté doit être un entier positif ou nul.")
            medicament = obtenir_medicament(conn, medicament_id)
            # Règle réglementaire (issue #12) : compter un stupéfiant est
            # une opération réservée aux comptes habilités, dès la saisie.
            if medicament["liste"] == "stupéfiants" and not autorise_controles:
                raise ErreurStock(
                    f"« {medicament['nom']} » est un stupéfiant : "
                    "l'inventaire de cette ligne exige la permission "
                    "« gerer_produits_controles »."
                )
            conn.execute(
                "INSERT INTO lignes_inventaire (inventaire_id, medicament_id, stock_reel)"
                " VALUES (?, ?, ?)",
                (inventaire_id, medicament_id, stock_reel),
            )
            lignes.append({
                "medicament_id": medicament_id,
                "nom": medicament["nom"],
                "avant": medicament["stock"],
                "apres": stock_reel,
                "ecart": stock_reel - medicament["stock"],
            })
    return {"id": inventaire_id, "statut": "brouillon", "lignes": lignes}


def valider_inventaire(
    conn: sqlite3.Connection,
    inventaire_id: int,
    *,
    utilisateur_id: int | None = None,
    autorise_controles: bool = False,
) -> dict:
    """Valide un inventaire en brouillon : applique les quantités comptées, de façon tracée.

    La permission « inventaire » est exigée par la route (403 sinon) ; ici,
    la validation applique chaque ligne et journalise, PAR LIGNE MODIFIÉE,
    l'ancienne et la nouvelle quantité (colonnes avant/apres du journal),
    l'opérateur (utilisateur_id), la date de l'horloge Africa/Porto-Novo et le
    numéro de lot concerné. Une ligne de stupéfiants (liste = « stupéfiants »)
    est refusée sans la permission « gerer_produits_controles » ; un inventaire
    déjà validé est refusé. Tout ou rien : si une ligne est refusée, rien n'est
    appliqué.
    """
    inventaire = conn.execute(
        "SELECT * FROM inventaires WHERE id = ?", (inventaire_id,)
    ).fetchone()
    if inventaire is None:
        raise ErreurStock(f"Aucun inventaire avec l'identifiant {inventaire_id}.")
    if inventaire["statut"] == "valide":
        raise ErreurStock("Cet inventaire est déjà validé.")
    lignes = conn.execute(
        """
        SELECT l.medicament_id, l.stock_reel
        FROM lignes_inventaire l
        WHERE l.inventaire_id = ?
        """,
        (inventaire_id,),
    ).fetchall()
    if not lignes:
        raise ErreurStock("L'inventaire est vide.")
    # Premier passage : vérifier TOUTES les lignes (article connu, règle des
    # stupéfiants) avant d'appliquer la moindre écriture.
    pour_lignes: list[tuple[int, int]] = []
    for ligne in lignes:
        medicament = obtenir_medicament(conn, ligne["medicament_id"])
        if medicament["liste"] == "stupéfiants" and not autorise_controles:
            raise ErreurStock(
                f"« {medicament['nom']} » est un stupéfiant : "
                "la validation de cette ligne exige la permission "
                "« gerer_produits_controles »."
            )
        pour_lignes.append((ligne["medicament_id"], ligne["stock_reel"]))
    resultats: list[dict] = []
    with transaction(conn, immediate=True):
        # Garde : le passage à « valide » est la première écriture de la
        # transaction (WHERE statut = 'brouillon', rowcount == 1). Deux
        # validations concurrentes ne peuvent plus s'appliquer deux fois :
        # la seconde trouve le statut déjà changé et est refusée.
        curseur = conn.execute(
            "UPDATE inventaires SET statut = 'valide', valide_le = datetime('now')"
            " WHERE id = ? AND statut = 'brouillon'",
            (inventaire_id,),
        )
        if curseur.rowcount != 1:
            raise ErreurStock("Cet inventaire est déjà validé.")
        for medicament_id, stock_reel in pour_lignes:
            # Le stock « avant » est relu DANS la transaction (verrou déjà
            # pris) : la valeur journalisée est bien celle qui précède l'écart.
            medicament = obtenir_medicament(conn, medicament_id)
            avant = medicament["stock"]
            ecart = stock_reel - avant
            # L'écart est porté sur les lots (ordre FEFO) : les quantités ne se
            # règlent qu'ici, jamais par modification directe du produit.
            lots_concernes = _appliquer_ecart_lots(conn, medicament_id, ecart)
            lot_libelle = (
                ", ".join(numero or "nouveau lot" for numero in lots_concernes)
                if lots_concernes
                else "aucun lot"
            )
            # La date tracée est celle de l'horloge unique Africa/Porto-Novo
            # (la colonne cree_le reste en UTC, convention du schéma).
            maintenant = horloge.heure_porto_novo().strftime("%Y-%m-%d %H:%M")
            journaliser_sans_commit(
                conn, utilisateur_id, "inventaire",
                f"« {medicament['nom']} » : stock {avant} → {stock_reel} "
                f"(compté {stock_reel}, écart {ecart:+d}, lot {lot_libelle}) "
                f"— {maintenant} (Africa/Porto-Novo)",
                avant=avant, apres=stock_reel,
            )
            resultats.append({
                "medicament_id": medicament_id,
                "nom": medicament["nom"],
                "avant": avant,
                "apres": stock_reel,
                "ecart": ecart,
            })
    return {"id": inventaire_id, "statut": "valide", "lignes": resultats}
