"""Copie miroir des consentements officine (SA-18)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .base_donnees import transaction

CATEGORIES: tuple[str, ...] = ("ventes", "clients", "prix")
ACTIONS_VENTES: tuple[str, ...] = ("vente", "annulation_vente")
ACTIONS_CLIENTS: tuple[str, ...] = ("ajout_client", "suppression_client")

LISTE_BLANCHE_AUDIT: tuple[str, ...] = (
    "connexion",
    "deconnexion",
    "creation_compte",
    "definition_modules",
    "definition_permissions",
    "activation_compte",
    "desactivation_compte",
    "changement_mot_de_passe",
    "reinitialisation_mot_de_passe",
    "ajout_forme",
    "identite_officine",
    "licence_enregistree",
    "licence_activee",
    "licence_suspendue",
    "sauvegarde",
    "mise_a_jour_demarree",
    "mise_a_jour_reussie",
    "mise_a_jour_echec",
    "mise_a_jour_retour_arriere",
    "ouverture_acces_maintenance",
    "fermeture_acces_maintenance",
    "consentement_accorde",
    "consentement_revoque",
)


def details_contient_prix(details: str) -> bool:
    texte = (details or "").lower()
    return "prix de vente" in texte or "prix d'achat" in texte


def categorie_requise(action: str, details: str) -> str | None:
    """Catégorie exigée pour accepter une copie d'audit, ou ``None`` si libre."""
    if action in ACTIONS_VENTES:
        return "ventes"
    if action in ACTIONS_CLIENTS:
        return "clients"
    if action == "modification_medicament" and details_contient_prix(details):
        return "prix"
    return None


def _ligne_active(
    conn: sqlite3.Connection,
    officine_id: int,
    categorie: str,
    *,
    maintenant: datetime | None = None,
) -> sqlite3.Row | None:
    if categorie not in CATEGORIES:
        return None
    reference = maintenant or datetime.now(timezone.utc)
    lignes = conn.execute(
        """
        SELECT * FROM consentements
        WHERE officine_id = ? AND categorie = ? AND revoque_le = ''
        ORDER BY id DESC
        """,
        (officine_id, categorie),
    ).fetchall()
    for ligne in lignes:
        try:
            fin = datetime.strptime(
                str(ligne["fin_le"]), "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if reference < fin:
            return ligne
    return None


def consentement_actif(
    conn: sqlite3.Connection, officine_id: int, categorie: str
) -> bool:
    return (
        _ligne_active(conn, officine_id, categorie) is not None
    )


def traiter_remontee(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    charge: dict,
) -> None:
    evenement = str(charge.get("evenement", "")).strip()
    if evenement not in ("accorde", "revoque"):
        raise ValueError("Événement consentement inconnu.")

    consentement_id = charge.get("consentement_officine_id")
    if not isinstance(consentement_id, int):
        raise ValueError("consentement_officine_id invalide.")

    categorie = str(charge.get("categorie", "")).strip().lower()
    if categorie not in CATEGORIES:
        raise ValueError("Catégorie de consentement invalide.")

    auteur_nom = str(charge.get("auteur_nom", "")).strip()
    debut_le = str(charge.get("debut_le", "")).strip()
    fin_le = str(charge.get("fin_le", "")).strip()
    revoque_le = str(charge.get("revoque_le", "")).strip()
    if evenement == "revoque" and not revoque_le:
        revoque_le = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    with transaction(conn):
        conn.execute(
            """
            INSERT INTO consentements
            (officine_id, consentement_officine_id, categorie, auteur_nom,
             debut_le, fin_le, revoque_le)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(officine_id, consentement_officine_id) DO UPDATE SET
                categorie = excluded.categorie,
                auteur_nom = excluded.auteur_nom,
                debut_le = excluded.debut_le,
                fin_le = excluded.fin_le,
                revoque_le = excluded.revoque_le
            """,
            (
                officine_id,
                consentement_id,
                categorie,
                auteur_nom,
                debut_le,
                fin_le,
                revoque_le,
            ),
        )
        action_journal = (
            "consentement_accorde"
            if evenement == "accorde"
            else "consentement_revoque"
        )
        conn.execute(
            "INSERT INTO journal_console (operateur, action, cible, details) "
            "VALUES (?, ?, ?, ?)",
            (
                "officine",
                action_journal,
                categorie,
                (
                    f"Consentement officine #{consentement_id} — "
                    f"{categorie} ; fin {fin_le}"
                    + (f" ; révoqué {revoque_le}" if revoque_le else "")
                ),
            ),
        )