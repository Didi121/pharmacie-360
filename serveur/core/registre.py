"""Registre officiel des stupéfiants (chantier F, issue #16).

Le registre est le document réglementaire des stupéfiants : chaque
dispensation d'un produit `liste = 'stupéfiants'` y écrit une ligne, dans la
MÊME transaction que la vente (si la ligne ne s'écrit pas, la vente n'existe
pas et le stock ne bouge pas).

La ligne est APPEND-ONLY : aucune fonction d'ici ne la modifie ni ne l'efface,
et les triggers SQLite de `schema.sql` l'interdisent même en SQL direct.
Les valeurs sensibles (spécialité, DCI, forme, dosage, liste, lot, auteur…)
sont recopiées en texte au moment de la vente et ne sont plus jamais relues
dans le catalogue : modifier ou supprimer ensuite le produit, le lot ou le
compte ne change rien à la ligne déjà écrite.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

# La grille officielle, dans l'ordre de saisie au comptoir : chaque champ doit
# être renseigné (une chaîne vide est refusée, message en français).
CHAMPS_ORDONNANCE: tuple[tuple[str, str], ...] = (
    ("date_prescription", "la date de prescription"),
    ("numero_ordonnance", "le numéro d'ordonnance"),
    ("prescripteur_nom", "le nom du prescripteur"),
    ("prescripteur_numero", "le numéro d'inscription à l'Ordre du prescripteur"),
    ("prescripteur_contact", "le contact du prescripteur"),
    ("prescripteur_qualite", "la qualité du prescripteur"),
    ("formation_sanitaire", "la formation sanitaire"),
    ("patient", "le malade (nom et contact) ou la personne mandatée"),
)


class ErreurRegistre(Exception):
    """Règle du registre violée (grille incomplète, liste manquante…)."""


def valider_ordonnance(ordonnance: object, nom_produit: str) -> dict:
    """Vérifie la grille officielle d'une ligne contrôlée et renvoie les valeurs normalisées.

    Chaque champ est obligatoire : une chaîne vide (ou un champ absent) est
    refusée avec un message en français qui nomme le produit et le champ —
    jamais une erreur brute de la base.
    """
    if not isinstance(ordonnance, dict):
        raise ErreurRegistre(
            f"« {nom_produit} » est un stupéfiant : "
            "la grille officielle de l'ordonnance est obligatoire."
        )
    valeurs: dict[str, str] = {}
    for champ, libelle in CHAMPS_ORDONNANCE:
        valeur = str(ordonnance.get(champ, "") or "").strip()
        if not valeur:
            raise ErreurRegistre(
                f"« {nom_produit} » est un stupéfiant : {libelle} est obligatoire."
            )
        valeurs[champ] = valeur
    try:
        datetime.strptime(valeurs["date_prescription"], "%Y-%m-%d")
    except ValueError as exc:
        raise ErreurRegistre(
            f"« {nom_produit} » est un stupéfiant : "
            "la date de prescription doit être au format AAAA-MM-JJ."
        ) from exc
    return valeurs


def prochain_numero_sans_commit(conn: sqlite3.Connection) -> int:
    """Réserve le numéro de registre suivant (séquentiel, jamais réutilisé).

    L'incrément est atomique : un seul INSERT … ON CONFLICT … RETURNING sur la
    table `compteurs`, sans lire la valeur d'abord (jamais de lire-puis-écrire).
    Deux caisses qui dispensent en même temps ne peuvent pas recevoir le même
    numéro. Appelé DANS la transaction de la vente : si la vente échoue, tout
    est annulé, y compris cette réservation (aucune ligne ne porte alors ce
    numéro).
    """
    ligne = conn.execute(
        """
        INSERT INTO compteurs (cle, valeur) VALUES ('registre_controles', 1)
        ON CONFLICT(cle) DO UPDATE SET valeur = valeur + 1
        RETURNING valeur
        """
    ).fetchone()
    return int(ligne["valeur"])


def ecrire_ligne_sans_commit(
    conn: sqlite3.Connection,
    *,
    vente_id: int,
    ordonnance: dict,
    medicament: dict,
    lot: dict,
    quantite: int,
    auteur_id: int,
    auteur_nom: str,
    date_dispensation: str,
) -> dict:
    """Écrit une ligne de dispensation du registre (sans valider la transaction).

    Tout est recopié ici, une fois pour toutes : la grille saisie au comptoir,
    les champs du produit (specialite, dci, forme, dosage, liste) et le lot
    sorti (lot_id, numero_lot, date_peremption), plus l'auteur en identifiant
    ET en texte. Renvoie la ligne écrite.
    """
    numero = prochain_numero_sans_commit(conn)
    conn.execute(
        """
        INSERT INTO registre_controles (
            numero_registre, vente_id, retour_de_id,
            date_prescription, numero_ordonnance, prescripteur_nom,
            prescripteur_numero, prescripteur_contact, prescripteur_qualite,
            formation_sanitaire, patient,
            date_dispensation, medicament_id, specialite, dci, forme, dosage,
            liste, quantite, prix_unitaire_min, lot_id, numero_lot,
            date_peremption, auteur_id, auteur_nom
        ) VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            numero, vente_id,
            ordonnance["date_prescription"], ordonnance["numero_ordonnance"],
            ordonnance["prescripteur_nom"], ordonnance["prescripteur_numero"],
            ordonnance["prescripteur_contact"], ordonnance["prescripteur_qualite"],
            ordonnance["formation_sanitaire"], ordonnance["patient"],
            date_dispensation, medicament["id"], medicament["nom"],
            medicament["dci"], medicament["forme"], medicament["dosage"],
            medicament["liste"], quantite, medicament["prix_vente_min"],
            lot["lot_id"], lot["numero_lot"], lot["date_peremption"],
            auteur_id, auteur_nom,
        ),
    )
    return {
        "numero_registre": numero,
        "vente_id": vente_id,
        "retour_de_id": 0,
        "specialite": medicament["nom"],
        "liste": medicament["liste"],
        "quantite": quantite,
        "prix_unitaire_min": medicament["prix_vente_min"],
        "numero_lot": lot["numero_lot"],
    }


def lignes_dispensation(conn: sqlite3.Connection, vente_id: int) -> list[sqlite3.Row]:
    """Les lignes de DISPENSATION du registre pour une vente (pas les retours)."""
    return conn.execute(
        "SELECT * FROM registre_controles WHERE vente_id = ? AND retour_de_id = 0 "
        "ORDER BY id",
        (vente_id,),
    ).fetchall()


def ajouter_retour_sans_commit(
    conn: sqlite3.Connection,
    ligne: sqlite3.Row,
    quantite_rendue: int,
    *,
    auteur_id: int | None = None,
    auteur_nom: str = "",
    date_retour: str,
) -> dict:
    """Ajoute la ligne de RETOUR d'une dispensation (vente annulée), sans la modifier.

    La première ligne reste intacte : on en ajoute une seconde, liée à la
    première (retour_de_id), avec la quantité rendue. Tous les champs sont
    recopiés DEPUIS la première ligne (jamais depuis le catalogue) : l'écriture
    originale est figée pour toujours. Sans auteur connu (annulation hors
    session), l'auteur de la première ligne est conservé — la ligne d'origine
    ne doit jamais être perdue.
    """
    numero = prochain_numero_sans_commit(conn)
    if auteur_id is None:
        auteur_id, auteur_nom = ligne["auteur_id"], ligne["auteur_nom"]
    conn.execute(
        """
        INSERT INTO registre_controles (
            numero_registre, vente_id, retour_de_id,
            date_prescription, numero_ordonnance, prescripteur_nom,
            prescripteur_numero, prescripteur_contact, prescripteur_qualite,
            formation_sanitaire, patient,
            date_dispensation, medicament_id, specialite, dci, forme, dosage,
            liste, quantite, prix_unitaire_min, lot_id, numero_lot,
            date_peremption, auteur_id, auteur_nom
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            numero, ligne["vente_id"], ligne["id"],
            ligne["date_prescription"], ligne["numero_ordonnance"],
            ligne["prescripteur_nom"], ligne["prescripteur_numero"],
            ligne["prescripteur_contact"], ligne["prescripteur_qualite"],
            ligne["formation_sanitaire"], ligne["patient"],
            date_retour, ligne["medicament_id"], ligne["specialite"],
            ligne["dci"], ligne["forme"], ligne["dosage"],
            ligne["liste"], quantite_rendue, ligne["prix_unitaire_min"],
            ligne["lot_id"], ligne["numero_lot"], ligne["date_peremption"],
            auteur_id, auteur_nom,
        ),
    )
    return {"numero_registre": numero, "retour_de_id": ligne["id"], "quantite": quantite_rendue}


def lister_registre(
    conn: sqlite3.Connection,
    *,
    limite: int = 200,
    decalage: int = 0,
) -> list[dict]:
    """La consultation du registre : toutes les lignes (dispensations et retours),
    la plus récente en premier. Lecture seule, paginée.

    Les colonnes gardent leurs noms officiels (`specialite`, `prescripteur_nom`…)
    pour que l'écran de consultation les affiche directement.
    """
    if limite < 1:
        raise ValueError("La limite doit être un entier strictement positif.")
    if decalage < 0:
        raise ValueError("Le décalage doit être un entier positif ou nul.")
    lignes = conn.execute(
        "SELECT * FROM registre_controles ORDER BY id DESC LIMIT ? OFFSET ?",
        (limite, decalage),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]
