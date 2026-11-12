"""Clé Ed25519 de la console (SA-08).

La clé privée est un fichier de 32 octets bruts, créé avec les droits `0600`
dans `console/data/cles/console.key` (dossier `0700`). Ce chemin est ignoré par
git : aucune clé privée n'est versionnée. La clé publique est encodée en
base64 standard pour être enregistrée sur une officine.
"""
from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from . import config

LONGUEUR_CLE_PRIVEE = 32
LONGUEUR_CLE_PUBLIQUE = 32


def _chemin(chemin: Path | None) -> Path:
    return Path(chemin) if chemin is not None else config.CHEMIN_CLE_PRIVEE


def _lire(chemin: Path) -> Ed25519PrivateKey:
    donnees = chemin.read_bytes()
    if len(donnees) != LONGUEUR_CLE_PRIVEE:
        raise RuntimeError(
            f"La clé privée de la console doit faire {LONGUEUR_CLE_PRIVEE} "
            f"octets (fichier {chemin})."
        )
    # Le fichier peut venir d'une restauration : on rétablit les droits.
    os.chmod(chemin, 0o600)
    return Ed25519PrivateKey.from_private_bytes(donnees)


def _creer(chemin: Path) -> Ed25519PrivateKey:
    dossier = chemin.parent
    dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(dossier, 0o700)

    cle = Ed25519PrivateKey.generate()
    graine = cle.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    descripteur = os.open(
        chemin,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    try:
        with os.fdopen(descripteur, "wb") as fichier:
            fichier.write(graine)
            fichier.flush()
            os.fsync(fichier.fileno())
    except Exception:
        chemin.unlink(missing_ok=True)
        raise
    return cle


def charger_ou_creer_cle_privee(
    chemin: Path | None = None,
) -> Ed25519PrivateKey:
    """La clé privée de la console, créée au premier usage si absente."""
    chemin = _chemin(chemin)
    if chemin.exists():
        return _lire(chemin)
    try:
        return _creer(chemin)
    except FileExistsError:
        # Une autre requête a créé la clé entre-temps.
        return _lire(chemin)


def cle_publique(chemin: Path | None = None) -> Ed25519PublicKey:
    """La clé publique correspondant à la clé privée de la console."""
    return charger_ou_creer_cle_privee(chemin).public_key()


def encoder_cle_publique(cle: Ed25519PublicKey) -> str:
    """Clé publique brute (32 octets) en base64 standard."""
    brute = cle.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(brute).decode("ascii")


def decoder_cle_publique(valeur: str) -> Ed25519PublicKey:
    """Décode une clé publique base64 ; refuse tout ce qui n'est pas 32 octets."""
    try:
        brute = base64.b64decode(str(valeur).strip(), validate=True)
    except (binascii.Error, ValueError, TypeError) as exc:
        raise ValueError("Clé publique Ed25519 invalide.") from exc
    if len(brute) != LONGUEUR_CLE_PUBLIQUE:
        raise ValueError("Clé publique Ed25519 invalide.")
    try:
        return Ed25519PublicKey.from_public_bytes(brute)
    except ValueError as exc:
        raise ValueError("Clé publique Ed25519 invalide.") from exc


def cle_publique_base64(chemin: Path | None = None) -> str:
    """La clé publique de la console, prête à être envoyée à une officine."""
    return encoder_cle_publique(cle_publique(chemin))


def charger_ou_creer_cle_publication(
    chemin: Path | None = None,
) -> Ed25519PrivateKey:
    """Clé privée de publication des paquets (SA-13), créée si absente."""
    chemin = Path(chemin) if chemin is not None else config.CHEMIN_CLE_PUBLICATION
    if chemin.exists():
        return _lire(chemin)
    try:
        return _creer(chemin)
    except FileExistsError:
        return _lire(chemin)


def cle_publique_publication_base64(chemin: Path | None = None) -> str:
    """Clé publique de publication, à communiquer aux officines."""
    return encoder_cle_publique(
        charger_ou_creer_cle_publication(chemin).public_key()
    )
