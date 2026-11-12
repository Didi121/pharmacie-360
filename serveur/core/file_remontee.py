"""File locale de remontée vers la console Super admin (SA-05, schéma v6).

La file est **locale et rejouable**. Elle ne fait aucun appel réseau : tant que
``PHARMACIE_CONSOLE_URL`` est vide (le défaut), ``envoyer_file()`` retourne
immédiatement et les lignes restent en place. L'envoi HTTP réel viendra avec
SA-10.

Règles :

- ``cle_idempotence`` est un UUID UNIQUE : réempiler la même clé ne crée pas de
  deuxième ligne et renvoie la ligne déjà présente ;
- une charge de plus de **64 Ko** est conservée localement avec le code
  ``charge_trop_grosse`` et n'est jamais envoyée — rien n'est coupé en silence ;
- le type est choisi dans une liste fermée ;
- aucune donnée métier n'est ajoutée ici : les appelants (santé, sauvegardes)
  décident de la charge.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from . import config
from .base_donnees import transaction

TYPES_REMONTEE: tuple[str, ...] = (
    "sante",
    "sauvegarde",
    "audit",
    "licence",
    "mise_a_jour",
    "maintenance",
)
TAILLE_MAX_CHARGE = 64 * 1024  # 64 Ko par ligne, en octets UTF-8.
CODES_ERREUR: tuple[str, ...] = (
    "",
    "charge_trop_grosse",
    "envoi_refuse",
    "reseau",
    "licence_suspendue",
)
CODE_CHARGE_TROP_GROSSE = "charge_trop_grosse"


class ErreurFile(Exception):
    """Valeur invalide pour une ligne de la file de remontée."""


def _normaliser_cle(cle_idempotence: str | uuid.UUID | None) -> str:
    """Une clé UUID canonique (minuscules), ou un UUID neuf si elle est absente."""
    if cle_idempotence is None:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(str(cle_idempotence)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ErreurFile(
            "La clé d'idempotence doit être un UUID valide."
        ) from exc


def _serialiser_charge(charge: object) -> str:
    """Valide et compacte la charge JSON (aucun texte d'exception stocké)."""
    valeur = charge
    if isinstance(charge, bytes):
        try:
            valeur = charge.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ErreurFile("La charge doit être un texte UTF-8.") from exc
    if isinstance(valeur, str):
        try:
            valeur = json.loads(valeur)
        except json.JSONDecodeError as exc:
            raise ErreurFile("La charge doit être un JSON valide.") from exc
    try:
        return json.dumps(
            valeur, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise ErreurFile("La charge doit être sérialisable en JSON.") from exc


def empiler_sans_commit(
    conn: sqlite3.Connection,
    type_remontee: str,
    charge: object,
    *,
    cle_idempotence: str | uuid.UUID | None = None,
) -> dict:
    """Empile une remontée SANS valider : à utiliser dans une transaction ouverte.

    La même clé d'idempotence ne crée qu'une ligne : si elle existe déjà, la
    ligne existante est renvoyée telle quelle (la charge n'est pas remplacée).
    Une charge trop grosse est marquée ``charge_trop_grosse`` mais reste locale.
    """
    if type_remontee not in TYPES_REMONTEE:
        raise ErreurFile(
            "Type de remontée inconnu. Valeurs acceptées : "
            + ", ".join(repr(valeur) for valeur in TYPES_REMONTEE)
            + "."
        )
    cle = _normaliser_cle(cle_idempotence)
    charge_json = _serialiser_charge(charge)
    taille = len(charge_json.encode("utf-8"))
    code_erreur = (
        CODE_CHARGE_TROP_GROSSE if taille > TAILLE_MAX_CHARGE else ""
    )

    conn.execute(
        """
        INSERT INTO file_remontee
            (cle_idempotence, type, charge_json, derniere_erreur_code)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cle_idempotence) DO NOTHING
        """,
        (cle, type_remontee, charge_json, code_erreur),
    )
    ligne = conn.execute(
        "SELECT * FROM file_remontee WHERE cle_idempotence = ?", (cle,)
    ).fetchone()
    assert ligne is not None  # insérée, ou déjà présente avec cette clé
    return dict(ligne)


def empiler(
    conn: sqlite3.Connection,
    type_remontee: str,
    charge: object,
    *,
    cle_idempotence: str | uuid.UUID | None = None,
) -> dict:
    """Empile une remontée et valide l'écriture (transaction propre)."""
    with transaction(conn):
        return empiler_sans_commit(
            conn, type_remontee, charge, cle_idempotence=cle_idempotence
        )


def compter_en_attente(conn: sqlite3.Connection) -> int:
    """Lignes encore à envoyer, hors charges définitivement bloquées."""
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM file_remontee "
            "WHERE envoye_le = '' AND derniere_erreur_code != ?",
            (CODE_CHARGE_TROP_GROSSE,),
        ).fetchone()[0]
    )


def compter_bloquees(conn: sqlite3.Connection) -> int:
    """Lignes conservées mais jamais envoyables (charge de plus de 64 Ko)."""
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM file_remontee "
            "WHERE envoye_le = '' AND derniere_erreur_code = ?",
            (CODE_CHARGE_TROP_GROSSE,),
        ).fetchone()[0]
    )


def envoyer_file(conn: sqlite3.Connection) -> dict:
    """Tente l'envoi de la file — sans réseau en SA-05.

    URL vide (défaut) : retour immédiat, aucune ligne modifiée, aucun socket.
    URL renseignée : l'envoi HTTP n'existe pas encore (SA-10) ; on le signale
    sans ouvrir de connexion et sans perdre de ligne.
    """
    restantes = compter_en_attente(conn)
    bloquees = compter_bloquees(conn)
    raison = (
        "console_non_configuree"
        if not config.CONSOLE_URL
        else "envoi_non_implemente"
    )
    return {
        "envoyees": 0,
        "restantes": restantes,
        "bloquees": bloquees,
        "raison": raison,
    }
