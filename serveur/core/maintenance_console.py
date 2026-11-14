"""Annonces d'accès maintenance vers la console (SA-17).

Le jeton en clair ne quitte l'officine que chiffré (Fernet). La clé dérive du
secret partagé ``PHARMACIE_CONSOLE_WRAP`` (même valeur que côté console).
"""
from __future__ import annotations

import base64
import hashlib
import os
import sqlite3
import uuid

from cryptography.fernet import Fernet

from . import config, file_remontee, officine
from .base_donnees import transaction


LONGUEUR_MIN_SECRET = 32


class SecretPartageInvalide(Exception):
    """``PHARMACIE_CONSOLE_WRAP`` absent ou trop court pour chiffrer le jeton."""


def verifier_secret_partage() -> None:
    """Exige la même longueur minimale que ``CONSOLE_SECRET`` (32 caractères)."""
    brut = os.getenv("PHARMACIE_CONSOLE_WRAP", "").strip()
    if len(brut) < LONGUEUR_MIN_SECRET:
        raise SecretPartageInvalide(
            "PHARMACIE_CONSOLE_WRAP doit faire au moins 32 caractères "
            "et être identique à CONSOLE_SECRET."
        )


def _cle_fernet() -> Fernet:
    verifier_secret_partage()
    brut = os.getenv("PHARMACIE_CONSOLE_WRAP", "").strip()
    cle = base64.urlsafe_b64encode(hashlib.sha256(brut.encode("utf-8")).digest())
    return Fernet(cle)


def chiffrer_jeton(jeton: str) -> str:
    """Chiffre le jeton pour la remontée ; lève si le secret partagé manque."""
    return _cle_fernet().encrypt(jeton.encode("utf-8")).decode("ascii")


def empiler_annonce(
    conn: sqlite3.Connection,
    *,
    evenement: str,
    acces_id: int,
    motif: str,
    expire_le: str,
    empreinte_jeton: str,
    jeton: str | None = None,
) -> None:
    """Empile une remontée ``maintenance`` (ouverture ou fermeture)."""
    if evenement not in ("ouverture", "fermeture"):
        raise ValueError("Événement maintenance inconnu.")
    identite = officine.lire_officine(conn)
    if identite is None:
        return
    # Sans console configurée, l'accès local reste utilisable à l'écran.
    if not config.CONSOLE_URL or not identite.get("cle_publique_console"):
        return

    charge: dict = {
        "evenement": evenement,
        "acces_officine_id": acces_id,
        "motif": motif,
        "expire_le": expire_le,
        "empreinte_jeton": empreinte_jeton,
    }
    if evenement == "ouverture" and jeton:
        charge["jeton_chiffre"] = chiffrer_jeton(jeton)

    cle = str(uuid.uuid5(uuid.NAMESPACE_OID, f"maintenance-{acces_id}-{evenement}"))
    with transaction(conn):
        file_remontee.empiler_sans_commit(
            conn, "maintenance", charge, cle_idempotence=cle
        )