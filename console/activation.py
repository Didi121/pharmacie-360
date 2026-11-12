"""Activation d'une officine par sa clé de licence (SA-09).

L'activation est l'exception du protocole : la console ne connaît pas encore
la clé publique de l'officine. Elle est donc protégée par TLS et par la clé de
licence, pas par une signature.

Règles du plan §7.1 :

- clé inconnue ou mal formée → refus (401), message unique « Clé refusée. » ;
- licence déjà liée à **une autre** clé publique → conflit (409), même message ;
- même clé + même clé publique → même réponse, sans deuxième officine ;
- la clé de licence n'est jamais écrite en base ni dans le journal.
"""
from __future__ import annotations

import sqlite3
import uuid

from . import cles, parc
from .base_donnees import transaction

MESSAGE_REFUS = "Clé refusée."
FORMULES = ("essai", "annuelle")
STATUTS = ("active", "suspendue", "expiree")


class ErreurActivation(Exception):
    """Activation refusée ; `statut_http` porte le code à renvoyer."""

    statut_http = 401


class CleRefusee(ErreurActivation):
    statut_http = 401


class LicenceDejaLiee(ErreurActivation):
    statut_http = 409


class DonneeInvalide(ErreurActivation):
    statut_http = 422


def _valider_identite(
    id_public: str, nom: str, ville: str
) -> tuple[str, str, str]:
    try:
        identifiant = str(uuid.UUID(str(id_public).strip()))
    except (AttributeError, ValueError) as exc:
        raise DonneeInvalide("L'identifiant public doit être un UUID.") from exc

    nom = str(nom or "").strip()
    if not nom:
        raise DonneeInvalide("Le nom de l'officine est obligatoire.")
    if len(nom) > 128:
        raise DonneeInvalide(
            "Le nom de l'officine est trop long (128 caractères maximum)."
        )

    ville = str(ville or "").strip()
    if len(ville) > 128:
        raise DonneeInvalide(
            "La ville de l'officine est trop longue (128 caractères maximum)."
        )
    return identifiant, nom, ville


def _ligne_licence(
    conn: sqlite3.Connection, empreinte: str
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT l.id AS licence_id,
               l.statut,
               l.formule,
               l.expire_le,
               o.id AS officine_id,
               o.id_public,
               o.nom,
               o.ville,
               o.cle_publique
        FROM licences AS l
        JOIN officines AS o ON o.id = l.officine_id
        WHERE l.cle_empreinte = ?
        """,
        (empreinte,),
    ).fetchone()


def _reponse(
    officine: dict, licence: dict, cle_publique_console: str
) -> dict:
    return {
        "id_public": officine["id_public"],
        "statut": licence["statut"],
        "formule": licence["formule"],
        "expire_le": licence["expire_le"],
        "cle_publique_console": cle_publique_console,
        "cle_publique_publication_console": cles.cle_publique_publication_base64(),
    }


def activer(
    conn: sqlite3.Connection,
    *,
    cle_licence: str,
    cle_publique: str,
    id_public: str,
    nom: str,
    ville: str = "",
) -> dict:
    """Épingle la clé publique de l'officine et renvoie l'état de la licence."""
    cle_licence = str(cle_licence or "").strip().upper()
    if not parc.FORMAT_CLE.fullmatch(cle_licence):
        raise CleRefusee(MESSAGE_REFUS)

    try:
        cle = cles.encoder_cle_publique(cles.decoder_cle_publique(cle_publique))
    except ValueError as exc:
        raise CleRefusee(MESSAGE_REFUS) from exc

    id_public, nom, ville = _valider_identite(id_public, nom, ville)
    empreinte = parc.empreinte_cle(cle_licence)

    ligne = _ligne_licence(conn, empreinte)
    if ligne is None:
        raise CleRefusee(MESSAGE_REFUS)

    existante = ligne["cle_publique"] or ""
    if existante:
        # Rejeu : même clé publique → même réponse. Autre clé → conflit.
        if existante != cle:
            raise LicenceDejaLiee(MESSAGE_REFUS)
        return _reponse(dict(ligne), dict(ligne), cles.cle_publique_base64())

    try:
        with transaction(conn):
            # Verrouille avant la relecture : deux activations simultanées ne
            # peuvent pas toutes les deux constater une clé encore libre.
            conn.execute("BEGIN IMMEDIATE")
            # Relecture dans la transaction : deux activations simultanées ne
            # doivent pas écraser la clé épinglée par la première.
            courante = _ligne_licence(conn, empreinte)
            if courante is None:
                raise CleRefusee(MESSAGE_REFUS)
            if courante["cle_publique"]:
                if courante["cle_publique"] != cle:
                    raise LicenceDejaLiee(MESSAGE_REFUS)
                return _reponse(
                    dict(courante), dict(courante), cles.cle_publique_base64()
                )
            conn.execute(
                "UPDATE officines SET id_public = ?, nom = ?, ville = ?, "
                "cle_publique = ? WHERE id = ?",
                (
                    id_public,
                    nom,
                    ville,
                    cle,
                    int(courante["officine_id"]),
                ),
            )
    except sqlite3.IntegrityError as exc:
        # Un autre officine porte déjà cet identifiant public.
        raise LicenceDejaLiee(MESSAGE_REFUS) from exc

    return _reponse(
        {"id_public": id_public},
        dict(ligne),
        cles.cle_publique_base64(),
    )
