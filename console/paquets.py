"""Publication et vérification des paquets de mise à jour (SA-13).

Un paquet est une archive ``.tar.gz`` du code, sans les données locales ni les
secrets. Un manifeste JSON contient la version, la version de schéma cible,
l'empreinte SHA-256 de l'archive et des notes. La console signe le manifeste
avec sa clé de publication dédiée.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from . import cles, config
from .base_donnees import transaction

EXCLUSIONS = {
    ".git",
    ".venv",
    ".env",
    "serveur/data",
    "console/data",
    "captures",
}


class ErreurPaquet(Exception):
    """Paquet invalide ou publication impossible."""


def _est_exclu(chemin: Path, racine: Path) -> bool:
    """Vrai si le chemin relatif touche un dossier ou un fichier exclus."""
    try:
        rel = chemin.relative_to(racine)
    except ValueError:
        return True
    parties = rel.parts
    if any(part in EXCLUSIONS for part in parties):
        return True
    if chemin.suffix == ".db":
        return True
    return False


def _empreinte_fichier(chemin: Path) -> str:
    sha = hashlib.sha256()
    with chemin.open("rb") as fichier:
        for morceau in iter(lambda: fichier.read(1024 * 1024), b""):
            sha.update(morceau)
    return sha.hexdigest()


def _lire_version(racine: Path) -> str:
    try:
        return (racine / "VERSION").read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ErreurPaquet("Fichier VERSION introuvable.") from exc


def _lire_schema_cible(racine: Path) -> int:
    """Récupère SCHEMA_VERSION depuis serveur/core/migrations.py."""
    migrations = racine / "serveur" / "core" / "migrations.py"
    try:
        texte = migrations.read_text(encoding="utf-8")
    except OSError as exc:
        raise ErreurPaquet("Fichier migrations.py introuvable.") from exc
    for ligne in texte.splitlines():
        if ligne.strip().startswith("SCHEMA_VERSION"):
            try:
                return int(ligne.split("=")[1].split("#")[0].strip())
            except (ValueError, IndexError) as exc:
                raise ErreurPaquet("SCHEMA_VERSION illisible.") from exc
    raise ErreurPaquet("SCHEMA_VERSION introuvable dans migrations.py.")


def _construire_archive(racine: Path, destination: Path) -> None:
    """Crée l'archive .tar.gz en excluant les données locales et secrets."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(destination, "w:gz") as archive:
        for chemin in sorted(racine.rglob("*")):
            if not chemin.exists() or chemin.is_symlink():
                continue
            if _est_exclu(chemin, racine):
                continue
            archive.add(chemin, arcname=chemin.relative_to(racine))


def _manifeste(
    *,
    version: str,
    version_schema_cible: int,
    empreinte_archive: str,
    notes: str,
    date: str,
) -> bytes:
    """Manifeste JSON canonique, signé octet pour octet."""
    contenu = {
        "version": version,
        "version_schema_cible": version_schema_cible,
        "empreinte_archive": empreinte_archive,
        "notes": notes,
        "date": date,
    }
    return json.dumps(
        contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _signer_manifeste(manifeste: bytes) -> str:
    """Signe le manifeste avec la clé de publication de la console."""
    cle_privee = cles.charger_ou_creer_cle_publication()
    signature = cle_privee.sign(manifeste)
    return base64.b64encode(signature).decode("ascii")


def _chemin_paquet(version: str) -> Path:
    """Dossier d'archive d'un paquet publié."""
    return config.DOSSIER_PAQUETS / version


def publier(
    conn: sqlite3.Connection,
    racine: Path | None = None,
    *,
    notes: str = "",
    operateur: str = "",
) -> dict:
    """Publie un paquet et renvoie ses métadonnées.

    L'archive et le manifeste sont écrits dans ``console/data/paquets/<version>/``.
    """
    racine = Path(racine) if racine is not None else config.RACINE_CODE
    version = _lire_version(racine)
    version_schema_cible = _lire_schema_cible(racine)

    dossier_paquet = _chemin_paquet(version)
    dossier_paquet.mkdir(parents=True, exist_ok=True)
    archive = dossier_paquet / "paquet.tar.gz"
    manifeste_path = dossier_paquet / "manifeste.json"

    _construire_archive(racine, archive)
    empreinte = _empreinte_fichier(archive)
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    manifeste = _manifeste(
        version=version,
        version_schema_cible=version_schema_cible,
        empreinte_archive=empreinte,
        notes=notes,
        date=date,
    )
    signature_manifeste = _signer_manifeste(manifeste)
    manifeste_path.write_bytes(manifeste)

    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO paquets "
                "(version, version_schema_cible, empreinte_archive, "
                "signature_manifeste, notes, date_publication) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    version,
                    version_schema_cible,
                    empreinte,
                    signature_manifeste,
                    notes,
                    date,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise ErreurPaquet(
            f"Un paquet de version {version} existe déjà."
        ) from exc

    return {
        "id": curseur.lastrowid,
        "version": version,
        "version_schema_cible": version_schema_cible,
        "empreinte_archive": empreinte,
        "signature_manifeste": signature_manifeste,
        "notes": notes,
        "date_publication": date,
    }


def lister_paquets(conn: sqlite3.Connection) -> list[dict]:
    """Tous les paquets, du plus récent au plus ancien."""
    lignes = conn.execute(
        "SELECT version, version_schema_cible, empreinte_archive, "
        "signature_manifeste, notes, date_publication, retire_le "
        "FROM paquets ORDER BY version DESC"
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def obtenir_paquet(conn: sqlite3.Connection, version: str) -> dict | None:
    """Un paquet par sa version, ou None s'il n'existe pas."""
    ligne = conn.execute(
        "SELECT version, version_schema_cible, empreinte_archive, "
        "signature_manifeste, notes, date_publication, retire_le "
        "FROM paquets WHERE version = ?",
        (str(version),),
    ).fetchone()
    return dict(ligne) if ligne is not None else None


def retirer_paquet(conn: sqlite3.Connection, version: str) -> dict:
    """Marque un paquet comme retiré. Renvoie le paquet ou lève ErreurPaquet."""
    paquet = obtenir_paquet(conn, version)
    if paquet is None:
        raise ErreurPaquet("Paquet introuvable.")
    if paquet["retire_le"]:
        raise ErreurPaquet("Paquet déjà retiré.")
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with transaction(conn):
        conn.execute(
            "UPDATE paquets SET retire_le = ? WHERE version = ?",
            (date, str(version)),
        )
    paquet["retire_le"] = date
    return paquet


def verifier_signature(manifeste: bytes, signature_base64: str) -> bool:
    """Vérifie la signature d'un manifeste avec la clé publique de publication."""
    try:
        cle_publique = cles.decoder_cle_publique(
            cles.cle_publique_publication_base64()
        )
    except ValueError:
        return False
    try:
        signature = base64.b64decode(signature_base64, validate=True)
    except Exception:
        return False
    try:
        cle_publique.verify(signature, manifeste)
    except Exception:
        return False
    return True


def empreinte_archive_valide(
    archive: Path, empreinte_attendue: str
) -> bool:
    """Vrai si l'empreinte SHA-256 de l'archive correspond au manifeste."""
    return _empreinte_fichier(archive) == empreinte_attendue
