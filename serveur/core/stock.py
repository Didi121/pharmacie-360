"""Gestion du stock de médicaments : ajout, modification, recherche, alertes.

Toutes les fonctions reçoivent la connexion SQLite en premier paramètre et ne
dépendent d'aucune interface : elles sont donc testables telles quelles.
"""
from __future__ import annotations

import sqlite3

from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurStock(Exception):
    """Problème métier sur le stock (donnée invalide, règle violée)."""


class MedicamentIntrouvable(ErreurStock):
    """Le médicament demandé n'existe pas."""


# Les champs qu'on a le droit de modifier via modifier_medicament().
CHAMPS_MODIFIABLES = frozenset(
    {"code", "nom", "dosage", "forme", "prix_achat_min", "prix_vente_min", "stock", "seuil_alerte"}
)


def _entier_positif(valeur: object, libelle: str) -> int:
    """Refuse tout ce qui n'est pas un entier positif ou nul (les booléens inclus)."""
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        raise ErreurStock(f"{libelle} doit être un entier positif ou nul.")
    return valeur


def valider_medicament(
    code: str,
    nom: str,
    prix_achat_min: object,
    prix_vente_min: object,
    stock: object,
    seuil_alerte: object,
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
        conditions.append("(nom LIKE ? OR code LIKE ? OR dosage LIKE ? OR forme LIKE ?)")
        parametres.extend([motif, motif, motif, motif])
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
    utilisateur_id: int | None = None,
) -> int:
    """Ajoute un médicament et renvoie son identifiant."""
    valeurs = valider_medicament(code, nom, prix_achat_min, prix_vente_min, stock, seuil_alerte)
    try:
        with transaction(conn):
            curseur = conn.execute(
                """
                INSERT INTO medicaments
                    (code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock, seuil_alerte)
                VALUES
                    (:code, :nom, :dosage, :forme, :prix_achat_min, :prix_vente_min, :stock, :seuil_alerte)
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
    )
    fusion.update(valeurs)
    assignments = ", ".join(f"{champ} = :{champ}" for champ in CHAMPS_MODIFIABLES)
    with transaction(conn):
        conn.execute(
            f"UPDATE medicaments SET {assignments}, modifie_le = datetime('now') WHERE id = :id",
            {**{champ: fusion[champ] for champ in CHAMPS_MODIFIABLES}, "id": medicament_id},
        )
        journaliser_sans_commit(
            conn, utilisateur_id, "modification_medicament",
            f"Modification du médicament n°{medicament_id}",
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
) -> dict:
    """Ajoute du stock à un médicament ; renvoie le médicament à jour."""
    if isinstance(quantite, bool) or not isinstance(quantite, int) or quantite <= 0:
        raise ErreurStock("La quantité à réapprovisionner doit être un entier strictement positif.")
    medicament = obtenir_medicament(conn, medicament_id)
    with transaction(conn):
        conn.execute(
            "UPDATE medicaments SET stock = stock + ?, modifie_le = datetime('now') WHERE id = ?",
            (quantite, medicament_id),
        )
        journaliser_sans_commit(
            conn, utilisateur_id, "reapprovisionnement",
            f"+{quantite} pour « {medicament['nom']} »",
        )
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
