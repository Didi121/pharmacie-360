"""Accès maintenance temporaire ouvert par le pharmacien (SA-16, schéma v10).

Le jeton de maintenance n'est **pas** un JWT de caissier : seule son empreinte
SHA-256 est conservée. Le texte du jeton ne va ni en base, ni dans le journal.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from . import sante
from .base_donnees import transaction
from .securite import journaliser_sans_commit

DUREE_MAX_MINUTES = 120
MOTIF_MIN_CARACTERES = 10
LONGUEUR_JETON_OCTETS = 32

_horloge: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


class ErreurAccesMaintenance(Exception):
    """Paramètres d'ouverture invalides."""


class JetonMaintenanceInvalide(Exception):
    """Jeton absent, inconnu, expiré ou fermé."""


def fixer_horloge(fournisseur: Callable[[], datetime] | None) -> None:
    """Injecte l'horloge (tests) ; None rétablit l'heure système UTC."""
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


def _lire_ligne(conn: sqlite3.Connection, acces_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM acces_maintenance WHERE id = ?", (acces_id,)
    ).fetchone()


def _acces_ouvert(ligne: sqlite3.Row, *, maintenant: datetime) -> bool:
    if str(ligne["ferme_le"] or "").strip():
        return False
    try:
        expire = datetime.strptime(
            str(ligne["expire_le"]), "%Y-%m-%d %H:%M:%S"
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return maintenant < expire


def _console_configuree(conn: sqlite3.Connection) -> bool:
    """Vrai si l'officine doit informer la console de ses accès maintenance."""
    from . import config, officine

    identite = officine.lire_officine(conn)
    if identite is None:
        return False
    return bool(config.CONSOLE_URL and identite.get("cle_publique_console"))


def _annoncer_fermetures(conn: sqlite3.Connection, lignes: list[sqlite3.Row]) -> None:
    from . import maintenance_console

    for ligne in lignes:
        maintenance_console.empiler_annonce(
            conn,
            evenement="fermeture",
            acces_id=int(ligne["id"]),
            motif=str(ligne["motif"]),
            expire_le=str(ligne["expire_le"]),
            empreinte_jeton=str(ligne["empreinte_jeton"]),
        )


def _fermer_sans_commit(
    conn: sqlite3.Connection,
    ligne: sqlite3.Row,
    *,
    utilisateur_id: int | None,
    motif_journal: str,
) -> None:
    if str(ligne["ferme_le"] or "").strip():
        return
    maintenant = _formater_utc(_maintenant())
    conn.execute(
        "UPDATE acces_maintenance SET ferme_le = ? WHERE id = ?",
        (maintenant, ligne["id"]),
    )
    journaliser_sans_commit(
        conn,
        utilisateur_id,
        "fermeture_acces_maintenance",
        motif_journal,
    )


def ouvrir_acces(
    conn: sqlite3.Connection,
    *,
    motif: str,
    duree_minutes: int,
    utilisateur_id: int,
) -> tuple[dict, str]:
    """Ouvre un accès maintenance et renvoie (ligne, jeton en clair une fois)."""
    motif = (motif or "").strip()
    if len(motif) < MOTIF_MIN_CARACTERES:
        raise ErreurAccesMaintenance(
            f"Le motif doit comporter au moins {MOTIF_MIN_CARACTERES} caractères."
        )
    if duree_minutes < 1 or duree_minutes > DUREE_MAX_MINUTES:
        raise ErreurAccesMaintenance(
            f"La durée doit être entre 1 et {DUREE_MAX_MINUTES} minutes."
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

    if _console_configuree(conn):
        from . import maintenance_console

        try:
            maintenance_console.verifier_secret_partage()
        except maintenance_console.SecretPartageInvalide as exc:
            raise ErreurAccesMaintenance(str(exc)) from exc

    jeton = secrets.token_urlsafe(LONGUEUR_JETON_OCTETS)
    empreinte = hashlib.sha256(jeton.encode("utf-8")).hexdigest()
    ouvert = _maintenant()
    expire = ouvert + timedelta(minutes=duree_minutes)
    fermes: list[sqlite3.Row] = []

    with transaction(conn):
        # Un accès encore ouvert est fermé avant d'en ouvrir un autre.
        ouverts = conn.execute(
            "SELECT * FROM acces_maintenance WHERE ferme_le = '' ORDER BY id DESC"
        ).fetchall()
        for ancien in ouverts:
            if _acces_ouvert(ancien, maintenant=ouvert):
                fermes.append(ancien)
                _fermer_sans_commit(
                    conn,
                    ancien,
                    utilisateur_id=utilisateur_id,
                    motif_journal=(
                        "Fermeture automatique : nouvel accès maintenance ouvert."
                    ),
                )

        curseur = conn.execute(
            """
            INSERT INTO acces_maintenance
            (auteur_id, auteur_nom, motif, ouvert_le, expire_le, empreinte_jeton)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                utilisateur_id,
                auteur_nom,
                motif,
                _formater_utc(ouvert),
                _formater_utc(expire),
                empreinte,
            ),
        )
        acces_id = int(curseur.lastrowid)
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "ouverture_acces_maintenance",
            (
                f"Accès maintenance ouvert : {motif} ; expire le "
                f"{_formater_utc(expire)} UTC."
            ),
        )

    ligne = _lire_ligne(conn, acces_id)
    assert ligne is not None
    from . import maintenance_console

    _annoncer_fermetures(conn, fermes)
    maintenance_console.empiler_annonce(
        conn,
        evenement="ouverture",
        acces_id=acces_id,
        motif=motif,
        expire_le=str(ligne["expire_le"]),
        empreinte_jeton=empreinte,
        jeton=jeton,
    )
    return dict(ligne), jeton


def fermer_acces(
    conn: sqlite3.Connection,
    *,
    utilisateur_id: int,
    acces_id: int | None = None,
) -> dict | None:
    """Ferme un accès ouvert (le plus récent si ``acces_id`` est absent)."""
    maintenant = _maintenant()
    if acces_id is not None:
        ligne = _lire_ligne(conn, acces_id)
        if ligne is None:
            raise ErreurAccesMaintenance("Accès maintenance introuvable.")
        cibles = [ligne]
    else:
        cibles = conn.execute(
            "SELECT * FROM acces_maintenance WHERE ferme_le = '' ORDER BY id DESC"
        ).fetchall()
        cibles = [l for l in cibles if _acces_ouvert(l, maintenant=maintenant)]
        if not cibles:
            return None
        cibles = [cibles[0]]

    with transaction(conn):
        for ligne in cibles:
            _fermer_sans_commit(
                conn,
                ligne,
                utilisateur_id=utilisateur_id,
                motif_journal=(
                    f"Fermeture manuelle de l'accès maintenance (motif : "
                    f"{ligne['motif']})."
                ),
            )

    from . import maintenance_console

    for ligne in cibles:
        maintenance_console.empiler_annonce(
            conn,
            evenement="fermeture",
            acces_id=int(ligne["id"]),
            motif=str(ligne["motif"]),
            expire_le=str(ligne["expire_le"]),
            empreinte_jeton=str(ligne["empreinte_jeton"]),
        )

    return dict(_lire_ligne(conn, int(cibles[0]["id"])))


def valider_jeton(conn: sqlite3.Connection, jeton: str) -> dict:
    """Contrôle le jeton de maintenance et referme l'accès s'il est expiré."""
    jeton = (jeton or "").strip()
    if not jeton:
        raise JetonMaintenanceInvalide("Jeton de maintenance requis.")

    empreinte = hashlib.sha256(jeton.encode("utf-8")).hexdigest()
    maintenant = _maintenant()
    ligne = conn.execute(
        """
        SELECT * FROM acces_maintenance
        WHERE empreinte_jeton = ? AND ferme_le = ''
        ORDER BY id DESC LIMIT 1
        """,
        (empreinte,),
    ).fetchone()
    if ligne is None:
        raise JetonMaintenanceInvalide("Jeton de maintenance invalide ou expiré.")

    if not _acces_ouvert(ligne, maintenant=maintenant):
        with transaction(conn):
            _fermer_sans_commit(
                conn,
                ligne,
                utilisateur_id=None,
                motif_journal=(
                    "Fermeture automatique : accès maintenance expiré."
                ),
            )
        _annoncer_fermetures(conn, [ligne])
        raise JetonMaintenanceInvalide("Jeton de maintenance invalide ou expiré.")

    return dict(ligne)


def instantane_maintenance(conn: sqlite3.Connection) -> dict:
    """Santé détaillée pour la maintenance (même noyau que l'officine authentifiée)."""
    return sante.enregistrer_instantane(conn)
