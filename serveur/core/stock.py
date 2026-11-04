"""Gestion du stock de médicaments : ajout, modification, recherche, alertes.

Toutes les fonctions reçoivent la connexion SQLite en premier paramètre et ne
dépendent d'aucune interface : elles sont donc testables telles quelles.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurStock(Exception):
    """Problème métier sur le stock (donnée invalide, règle violée)."""


class MedicamentIntrouvable(ErreurStock):
    """Le médicament demandé n'existe pas."""


# Les champs qu'on a le droit de modifier via modifier_medicament().
CHAMPS_MODIFIABLES = frozenset({
    "code", "nom", "dosage", "forme", "prix_achat_min", "prix_vente_min",
    "stock", "seuil_alerte", "fournisseur_id", "numero_lot", "date_peremption",
    "controle", "tva_taux", "dci",
})


def _entier_positif(valeur: object, libelle: str) -> int:
    """Refuse tout ce qui n'est pas un entier positif ou nul (les booléens inclus)."""
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        raise ErreurStock(f"{libelle} doit être un entier positif ou nul.")
    return valeur


def _taux_tva(valeur: object) -> int:
    """Le taux de TVA du produit en % (-1 = exonéré, 0 = taux global, 1..100)."""
    if valeur in (None, "", 0):
        return 0
    if isinstance(valeur, bool) or not isinstance(valeur, int) or not (-1 <= valeur <= 100):
        raise ErreurStock("Le taux de TVA doit être -1 (exonéré), 0 (taux global) ou entre 1 et 100.")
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
    controle: bool = False,
    tva_taux: object = 0,
    dci: str = "",
) -> dict:
    """Vérifie les champs d'un médicament et renvoie les valeurs normalisées."""
    if not str(code).strip():
        raise ErreurStock("Le code est obligatoire.")
    if not str(nom).strip():
        raise ErreurStock("Le nom est obligatoire.")
    return {
        "code": str(code).strip(),
        "nom": str(nom).strip(),
        "prix_achat_min": _entier_positif(prix_achat_min, "Le prix d'achat"),
        "prix_vente_min": _entier_positif(prix_vente_min, "Le prix de vente"),
        "stock": _entier_positif(stock, "Le stock"),
        "seuil_alerte": _entier_positif(seuil_alerte, "Le seuil d'alerte"),
        "numero_lot": str(numero_lot).strip(),
        "date_peremption": _valider_date(date_peremption),
        "fournisseur_id": _normaliser_fournisseur(fournisseur_id),
        "controle": 1 if controle else 0,
        "tva_taux": _taux_tva(tva_taux),
        "dci": str(dci).strip(),
    }


# --- Lecture --------------------------------------------------------------

def obtenir_medicament(conn: sqlite3.Connection, medicament_id: int) -> dict:
    """Renvoie le médicament, ou lève MedicamentIntrouvable."""
    ligne = conn.execute(
        "SELECT * FROM medicaments WHERE id = ?", (medicament_id,)
    ).fetchone()
    if ligne is None:
        raise MedicamentIntrouvable(f"Aucun médicament avec l'identifiant {medicament_id}.")
    return dict(ligne)


def lister_medicaments(
    conn: sqlite3.Connection,
    *,
    recherche: str = "",
    en_alerte: bool = False,
) -> list[dict]:
    """Liste les médicaments, avec recherche facultative (nom, code, dosage, forme)
    et filtre facultatif sur les alertes (stock <= seuil). Tri par nom."""
    conditions: list[str] = []
    parametres: list[object] = []
    if recherche.strip():
        motif = f"%{recherche.strip()}%"
        conditions.append("(nom LIKE ? OR code LIKE ? OR dosage LIKE ? OR forme LIKE ? OR dci LIKE ?)")
        parametres.extend([motif, motif, motif, motif, motif])
    if en_alerte:
        conditions.append("stock <= seuil_alerte")
    requete = "SELECT * FROM medicaments"
    if conditions:
        requete += " WHERE " + " AND ".join(conditions)
    requete += " ORDER BY nom COLLATE NOCASE"
    return [dict(ligne) for ligne in conn.execute(requete, parametres)]


def lister_alertes(conn: sqlite3.Connection) -> list[dict]:
    """Les médicaments dont le stock est au seuil d'alerte ou en dessous."""
    return lister_medicaments(conn, en_alerte=True)


def lister_peremptions(conn: sqlite3.Connection, *, horizon_jours: int = 90) -> list[dict]:
    """Les médicaments périmés ou proches de la péremption (horizon en jours).

    Seuls les articles avec une date de péremption connue sont examinés.
    """
    # date() de SQLite accepte 'now' ; on compare en texte ISO (AAAA-MM-JJ trie correctement).
    lignes = conn.execute(
        """
        SELECT *, julianday(date_peremption) - julianday(date('now')) AS jours_restants
        FROM medicaments
        WHERE date_peremption != ''
          AND date_peremption <= date('now', ?)
        ORDER BY date_peremption
        """,
        (f"+{horizon_jours} days",),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def valeur_stock_achat(conn: sqlite3.Connection) -> int:
    """La valeur totale du stock au prix d'achat courant, en unités mineures.

    Chaque article est valorisé à son prix d'achat courant (prix_achat_min) :
    c'est la même référence que les marges, qui figent ce prix au moment de la
    vente. La valeur du stock reste donc cohérente avec les marges affichées
    (prix d'achat courant par produit, pas de traçabilité de lot valorisée).
    """
    ligne = conn.execute(
        "SELECT COALESCE(SUM(stock * prix_achat_min), 0) AS total FROM medicaments"
    ).fetchone()
    return ligne["total"]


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
    controle: bool = False,
    tva_taux: object = 0,
    dci: str = "",
    utilisateur_id: int | None = None,
) -> int:
    """Ajoute un médicament et renvoie son identifiant."""
    valeurs = valider_medicament(
        code, nom, prix_achat_min, prix_vente_min, stock, seuil_alerte,
        numero_lot=numero_lot, date_peremption=date_peremption,
        fournisseur_id=fournisseur_id, controle=controle,
        tva_taux=tva_taux, dci=dci,
    )
    try:
        with transaction(conn):
            curseur = conn.execute(
                """
                INSERT INTO medicaments
                    (code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock, seuil_alerte,
                     fournisseur_id, numero_lot, date_peremption, controle, tva_taux, dci)
                VALUES
                    (:code, :nom, :dosage, :forme, :prix_achat_min, :prix_vente_min, :stock, :seuil_alerte,
                     :fournisseur_id, :numero_lot, :date_peremption, :controle, :tva_taux, :dci)
                """,
                {**valeurs, "dosage": str(dosage).strip(), "forme": str(forme).strip()},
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
    inconnus = set(champs) - CHAMPS_MODIFIABLES
    if inconnus:
        raise ErreurStock(f"Champ(s) inconnu(s) : {', '.join(sorted(inconnus))}.")
    if not champs:
        raise ErreurStock("Aucun champ à modifier.")
    medicament = obtenir_medicament(conn, medicament_id)
    fusion = {**medicament, **champs}
    valeurs = valider_medicament(
        fusion["code"], fusion["nom"], fusion["prix_achat_min"],
        fusion["prix_vente_min"], fusion["stock"], fusion["seuil_alerte"],
        numero_lot=fusion.get("numero_lot", ""),
        date_peremption=fusion.get("date_peremption", ""),
        fournisseur_id=fusion.get("fournisseur_id"),
        controle=bool(fusion.get("controle", 0)),
        tva_taux=fusion.get("tva_taux", 0),
        dci=fusion.get("dci", ""),
    )
    # Suivi des prix : tout changement d'achat ou de vente est journalisé (ancien → nouveau).
    changements = []
    if "prix_vente_min" in champs and champs["prix_vente_min"] != medicament["prix_vente_min"]:
        changements.append(f"prix de vente : {medicament['prix_vente_min']} → {champs['prix_vente_min']}")
    if "prix_achat_min" in champs and champs["prix_achat_min"] != medicament["prix_achat_min"]:
        changements.append(f"prix d'achat : {medicament['prix_achat_min']} → {champs['prix_achat_min']}")
    fusion.update(valeurs)
    assignments = ", ".join(f"{champ} = :{champ}" for champ in CHAMPS_MODIFIABLES)
    with transaction(conn):
        conn.execute(
            f"UPDATE medicaments SET {assignments}, modifie_le = datetime('now') WHERE id = :id",
            {**{champ: fusion[champ] for champ in CHAMPS_MODIFIABLES}, "id": medicament_id},
        )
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
    controle: bool = False,
    tva_taux: object = 0,
    dci: str = "",
) -> dict:
    """Ajoute du stock à un médicament et renvoie le médicament à jour.

    Les informations de traçabilité fournies (lot, péremption, fournisseur)
    mettent à jour la fiche produit ; chaque réception est journalisée.
    """
    if isinstance(quantite, bool) or not isinstance(quantite, int) or quantite <= 0:
        raise ErreurStock("La quantité à réapprovisionner doit être un entier strictement positif.")
    medicament = obtenir_medicament(conn, medicament_id)
    champs: dict[str, object] = {}
    if str(numero_lot).strip():
        champs["numero_lot"] = str(numero_lot).strip()
    if str(date_peremption).strip():
        champs["date_peremption"] = _valider_date(date_peremption)
    if fournisseur_id not in (None, "", 0):
        champs["fournisseur_id"] = _normaliser_fournisseur(fournisseur_id)
    with transaction(conn):
        conn.execute(
            "UPDATE medicaments SET stock = stock + ?, modifie_le = datetime('now') WHERE id = ?",
            (quantite, medicament_id),
        )
        if champs:
            assignments = ", ".join(f"{champ} = ?" for champ in champs)
            conn.execute(
                f"UPDATE medicaments SET {assignments}, modifie_le = datetime('now') WHERE id = ?",
                (*champs.values(), medicament_id),
            )
        details = f"+{quantite} pour « {medicament['nom']} »"
        if "numero_lot" in champs:
            details += f" (lot {champs['numero_lot']})"
        if "date_peremption" in champs:
            details += f" (péremption {champs['date_peremption']})"
        if "fournisseur_id" in champs:
            details += f" (fournisseur n°{champs['fournisseur_id']})"
        journaliser_sans_commit(conn, utilisateur_id, "reapprovisionnement", details)
    return obtenir_medicament(conn, medicament_id)


def enregistrer_inventaire(
    conn: sqlite3.Connection,
    ajustements: list[dict],
    *,
    utilisateur_id: int | None = None,
) -> list[dict]:
    """Applique les stocks comptés lors d'un inventaire et renvoie les écarts.

    ajustements : liste de {"medicament_id": int, "stock_reel": int}.
    Chaque écart (compté - théorique) est journalisé dans l'audit.
    """
    if not ajustements:
        raise ErreurStock("L'inventaire est vide.")
    resultats: list[dict] = []
    with transaction(conn):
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
            ecart = stock_reel - medicament["stock"]
            conn.execute(
                "UPDATE medicaments SET stock = ?, modifie_le = datetime('now') WHERE id = ?",
                (stock_reel, medicament_id),
            )
            journaliser_sans_commit(
                conn, utilisateur_id, "inventaire",
                f"« {medicament['nom']} » : compté {stock_reel}, écart {ecart:+d}",
            )
            resultats.append({
                "medicament_id": medicament_id,
                "nom": medicament["nom"],
                "avant": medicament["stock"],
                "apres": stock_reel,
                "ecart": ecart,
            })
    return resultats
