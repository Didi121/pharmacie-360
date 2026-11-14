"""Consentements explicites du pharmacien (SA-18).

L'officine décide localement ; la console reçoit une copie via remontée signée.
"""
from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from . import config, file_remontee, officine
from .base_donnees import transaction
from .securite import journaliser_sans_commit

CATEGORIES: tuple[str, ...] = ("ventes", "clients", "prix")
DUREE_MIN_JOURS = 1
DUREE_MAX_JOURS = 30

ACTIONS_VENTES: tuple[str, ...] = ("vente", "annulation_vente")
ACTIONS_CLIENTS: tuple[str, ...] = ("ajout_client", "suppression_client")

_horloge: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


class ErreurConsentement(Exception):
    """Paramètres d'accord ou de révocation invalides."""


def fixer_horloge(fournisseur: Callable[[], datetime] | None) -> None:
    global _horloge
    if fournisseur is None:
        _horloge = lambda: datetime.now(timezone.utc)
    else:
        _horloge = fournisseur


def reinitialiser_horloge() -> None:
    fixer_horloge(None)


def _maintenant() -> datetime:
    instant = _horloge()
    if instant.tzinfo is None:
        return instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(timezone.utc)


def _formater_utc(instant: datetime) -> str:
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def details_contient_prix(details: str) -> bool:
    """Vrai si le texte de journal porte un changement de prix."""
    texte = (details or "").lower()
    return "prix de vente" in texte or "prix d'achat" in texte


def categorie_pour_action(action: str, details: str) -> str | None:
    """Catégorie de consentement exigée, ou ``None`` si liste blanche / hors périmètre."""
    if action in file_remontee.LISTE_BLANCHE_AUDIT:
        return None
    if action in ACTIONS_VENTES:
        return "ventes"
    if action in ACTIONS_CLIENTS:
        return "clients"
    if action == "modification_medicament" and details_contient_prix(details):
        return "prix"
    return None


def _ligne_active(
    conn: sqlite3.Connection, categorie: str, *, maintenant: datetime
) -> sqlite3.Row | None:
    if categorie not in CATEGORIES:
        return None
    lignes = conn.execute(
        """
        SELECT * FROM consentements
        WHERE categorie = ? AND revoque_le = ''
        ORDER BY id DESC
        """,
        (categorie,),
    ).fetchall()
    for ligne in lignes:
        try:
            fin = datetime.strptime(
                str(ligne["fin_le"]), "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if maintenant < fin:
            return ligne
    return None


def actif(conn: sqlite3.Connection, categorie: str) -> bool:
    """Consentement non révoqué et non échu pour cette catégorie."""
    return _ligne_active(conn, categorie, maintenant=_maintenant()) is not None


def lister(conn: sqlite3.Connection) -> list[dict]:
    lignes = conn.execute(
        "SELECT * FROM consentements ORDER BY id DESC"
    ).fetchall()
    maintenant = _maintenant()
    resultat: list[dict] = []
    for ligne in lignes:
        item = dict(ligne)
        categorie = str(ligne["categorie"])
        active = _ligne_active(conn, categorie, maintenant=maintenant)
        item["actif"] = (
            active is not None and int(active["id"]) == int(ligne["id"])
        )
        resultat.append(item)
    return resultat


def empiler_annonce(
    conn: sqlite3.Connection,
    *,
    evenement: str,
    consentement_id: int,
) -> None:
    """Informe la console d'un accord ou d'une révocation."""
    if evenement not in ("accorde", "revoque"):
        return
    ligne = conn.execute(
        "SELECT * FROM consentements WHERE id = ?", (consentement_id,)
    ).fetchone()
    if ligne is None:
        return
    identite = officine.lire_officine(conn)
    if identite is None or not config.CONSOLE_URL:
        return
    if not identite.get("cle_publique_console"):
        return

    charge = {
        "evenement": evenement,
        "consentement_officine_id": consentement_id,
        "categorie": str(ligne["categorie"]),
        "auteur_nom": str(ligne["auteur_nom"]),
        "debut_le": str(ligne["debut_le"]),
        "fin_le": str(ligne["fin_le"]),
        "revoque_le": str(ligne["revoque_le"] or ""),
    }
    cle = str(
        uuid.uuid5(
            uuid.NAMESPACE_OID,
            f"consentement-{consentement_id}-{evenement}",
        )
    )
    with transaction(conn):
        file_remontee.empiler_sans_commit(
            conn, "consentement", charge, cle_idempotence=cle
        )


def accorder(
    conn: sqlite3.Connection,
    *,
    categorie: str,
    duree_jours: int,
    utilisateur_id: int,
) -> dict:
    """Accorde une catégorie pour 1 à 30 jours (UTC)."""
    categorie = (categorie or "").strip().lower()
    if categorie not in CATEGORIES:
        raise ErreurConsentement(
            "Catégorie inconnue. Valeurs acceptées : ventes, clients, prix."
        )
    if duree_jours < DUREE_MIN_JOURS or duree_jours > DUREE_MAX_JOURS:
        raise ErreurConsentement(
            f"La durée doit être entre {DUREE_MIN_JOURS} et {DUREE_MAX_JOURS} jours."
        )

    ligne_utilisateur = conn.execute(
        "SELECT nom_utilisateur FROM utilisateurs WHERE id = ?",
        (utilisateur_id,),
    ).fetchone()
    auteur_nom = (
        str(ligne_utilisateur["nom_utilisateur"])
        if ligne_utilisateur is not None
        else ""
    )

    debut = _maintenant()
    fin = debut + timedelta(days=duree_jours)

    revoques_auto: list[int] = []
    with transaction(conn):
        actifs = conn.execute(
            """
            SELECT * FROM consentements
            WHERE categorie = ? AND revoque_le = ''
            """,
            (categorie,),
        ).fetchall()
        for ancien in actifs:
            if _ligne_active(conn, categorie, maintenant=debut) is ancien:
                conn.execute(
                    "UPDATE consentements SET revoque_le = ? WHERE id = ?",
                    (_formater_utc(debut), ancien["id"]),
                )
                revoques_auto.append(int(ancien["id"]))
                journaliser_sans_commit(
                    conn,
                    utilisateur_id,
                    "consentement_revoque",
                    (
                        f"Révocation automatique : nouvel accord « {categorie} » "
                        f"(consentement #{ancien['id']})."
                    ),
                )

        curseur = conn.execute(
            """
            INSERT INTO consentements
            (categorie, auteur_id, auteur_nom, debut_le, fin_le)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                categorie,
                utilisateur_id,
                auteur_nom,
                _formater_utc(debut),
                _formater_utc(fin),
            ),
        )
        consentement_id = int(curseur.lastrowid)
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "consentement_accorde",
            (
                f"Consentement « {categorie} » accordé jusqu'au "
                f"{_formater_utc(fin)} UTC (consentement #{consentement_id})."
            ),
        )

    for ancien_id in revoques_auto:
        empiler_annonce(conn, evenement="revoque", consentement_id=ancien_id)
    empiler_annonce(conn, evenement="accorde", consentement_id=consentement_id)
    ligne = conn.execute(
        "SELECT * FROM consentements WHERE id = ?", (consentement_id,)
    ).fetchone()
    assert ligne is not None
    return dict(ligne)


def revoquer(
    conn: sqlite3.Connection,
    *,
    categorie: str,
    utilisateur_id: int,
) -> dict:
    """Révoque le consentement actif de la catégorie, s'il existe."""
    categorie = (categorie or "").strip().lower()
    if categorie not in CATEGORIES:
        raise ErreurConsentement(
            "Catégorie inconnue. Valeurs acceptées : ventes, clients, prix."
        )

    maintenant = _maintenant()
    ligne = _ligne_active(conn, categorie, maintenant=maintenant)
    if ligne is None:
        raise ErreurConsentement(
            f"Aucun consentement actif pour la catégorie « {categorie} »."
        )

    with transaction(conn):
        conn.execute(
            "UPDATE consentements SET revoque_le = ? WHERE id = ?",
            (_formater_utc(maintenant), int(ligne["id"])),
        )
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "consentement_revoque",
            (
                f"Consentement « {categorie} » révoqué "
                f"(consentement #{ligne['id']})."
            ),
        )

    empiler_annonce(conn, evenement="revoque", consentement_id=int(ligne["id"]))
    mise_a_jour = conn.execute(
        "SELECT * FROM consentements WHERE id = ?", (int(ligne["id"]),)
    ).fetchone()
    assert mise_a_jour is not None
    return dict(mise_a_jour)