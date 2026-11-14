"""Signature Ed25519 des messages officine ↔ console (SA-08).

La chaîne canonique est celle du plan §7.2 : cinq lignes UTF-8, sans espace
superflu et sans fin de ligne ajoutée.

    POST
    /api/remontees
    1700000000
    6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c
    <hex sha256 du corps brut>

La signature est encodée en base64 standard. La réponse de la console est
signée de la même façon, avec les en-têtes de la requête (même méthode, même
chemin, même horodatage, même nonce) et l'empreinte du corps de la réponse.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

ECART_HORLOGE_MAX_S = 5 * 60
DUREE_NONCE_S = 24 * 60 * 60
MESSAGE_401 = "Signature, horodatage ou nonce invalide."


class ErreurSignature(Exception):
    """Signature absente, mal encodée ou invalide."""


def chaine_canonique(
    methode: str,
    chemin: str,
    horodatage: int | str,
    nonce: str,
    corps: bytes,
) -> bytes:
    """Les cinq lignes exactes qui sont signées, en UTF-8."""
    empreinte = hashlib.sha256(corps).hexdigest()
    lignes = [str(methode), str(chemin), str(horodatage), str(nonce), empreinte]
    return "\n".join(lignes).encode("utf-8")


def signer(
    cle_privee: Ed25519PrivateKey,
    methode: str,
    chemin: str,
    horodatage: int | str,
    nonce: str,
    corps: bytes,
) -> str:
    """Signe la chaîne canonique et renvoie la signature base64 standard."""
    signature = cle_privee.sign(
        chaine_canonique(methode, chemin, horodatage, nonce, corps)
    )
    return base64.b64encode(signature).decode("ascii")


def verifier(
    cle_publique: Ed25519PublicKey,
    signature_base64: str,
    methode: str,
    chemin: str,
    horodatage: int | str,
    nonce: str,
    corps: bytes,
) -> bool:
    """Vrai si la signature correspond exactement aux octets canoniques."""
    if not signature_base64:
        return False
    try:
        signature = base64.b64decode(signature_base64, validate=True)
    except (binascii.Error, ValueError, TypeError):
        return False
    try:
        cle_publique.verify(
            signature,
            chaine_canonique(methode, chemin, horodatage, nonce, corps),
        )
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def horodatage_acceptable(
    horodatage: int, maintenant: int | None = None
) -> bool:
    """Refuse un écart d'horloge de plus de cinq minutes, dans les deux sens."""
    reference = int(time.time()) if maintenant is None else int(maintenant)
    try:
        ecart = abs(reference - int(horodatage))
    except (TypeError, ValueError):
        return False
    return ecart <= ECART_HORLOGE_MAX_S
