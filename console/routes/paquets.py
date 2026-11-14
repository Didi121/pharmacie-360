"""Publication et téléchargement des paquets de mise à jour (SA-13).

- ``POST /api/paquets`` : publie une archive signée (opérateur authentifié).
- ``GET /api/paquets`` : liste les paquets publiés (opérateur authentifié).
- ``POST /api/paquets/{version}/retirer`` : retire un paquet (opérateur).
- ``GET /api/paquets/{version}/telecharger`` : télécharge un paquet signé
  (officine activée, requête signée).
"""
from __future__ import annotations

import base64
import sqlite3
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import cles, config, nonces, paquets as paquets_module, parc, signature
from ..base_donnees import transaction
from ..dependances import obtenir_connexion
from .auth import operateur_courant

routeur = APIRouter(prefix="/api/paquets", tags=["paquets"])

MESSAGE_401 = signature.MESSAGE_401
MESSAGE_LICENCE = "Licence suspendue."
MESSAGE_RETRAIT = "Paquet déjà retiré."


class DemandePublication(BaseModel):
    notes: str = Field(default="", max_length=2048)


def _entete(request: Request, nom: str) -> str:
    valeur = request.headers.get(nom, "").strip()
    if not valeur:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )
    return valeur


def _verifier_officine_signee(request: Request, conn: sqlite3.Connection) -> dict:
    """Vérifie la signature, le nonce et la licence d'une officine."""
    identifiant = _entete(request, "X-Officine-Id")
    horodatage_brut = _entete(request, "X-Horodatage")
    nonce_brut = _entete(request, "X-Nonce")
    signature_brute = _entete(request, "X-Signature")

    try:
        horodatage = int(horodatage_brut)
        nonce = str(uuid.UUID(nonce_brut))
        id_public = str(uuid.UUID(identifiant))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        ) from exc

    if not signature.horodatage_acceptable(horodatage):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )

    officine = parc.obtenir_officine(conn, id_public)
    if officine is None or not officine["cle_publique"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )

    try:
        cle_publique_officine = cles.decoder_cle_publique(
            officine["cle_publique"]
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        ) from exc

    corps = b""
    if not signature.verifier(
        cle_publique_officine,
        signature_brute,
        request.method,
        request.url.path,
        horodatage_brut,
        nonce_brut,
        corps,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )

    if parc.licence_pour_officine(conn, officine["id"]) is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_LICENCE,
        )

    maintenant = int(time.time())
    with transaction(conn):
        if not nonces.enregistrer(conn, officine["id"], nonce, maintenant):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=MESSAGE_401,
            )
        nonces.purger(conn, maintenant)

    return officine


@routeur.post("", status_code=status.HTTP_201_CREATED)
def publier(
    demande: DemandePublication,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    operateur: dict = Depends(operateur_courant),
) -> dict:
    """Publie un paquet depuis la racine du code."""
    try:
        resultat = paquets_module.publier(
            conn,
            config.RACINE_CODE,
            notes=demande.notes,
            operateur=operateur["nom_utilisateur"],
        )
    except paquets_module.ErreurPaquet as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    parc.journaliser(
        conn,
        operateur=operateur["nom_utilisateur"],
        action="publication_paquet",
        cible=f"paquet:{resultat['version']}",
        details=f"Paquet {resultat['version']} publié (schéma cible {resultat['version_schema_cible']}).",
    )
    return resultat


@routeur.get("")
def lister(
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    _operateur: dict = Depends(operateur_courant),
) -> list[dict]:
    """Liste tous les paquets publiés."""
    return paquets_module.lister_paquets(conn)


@routeur.post("/{version}/retirer")
def retirer(
    version: str,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    operateur: dict = Depends(operateur_courant),
) -> dict:
    """Retire un paquet : les officines ne pourront plus le télécharger."""
    try:
        resultat = paquets_module.retirer_paquet(conn, version)
    except paquets_module.ErreurPaquet as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    parc.journaliser(
        conn,
        operateur=operateur["nom_utilisateur"],
        action="retrait_paquet",
        cible=f"paquet:{version}",
        details=f"Paquet {version} retiré.",
    )
    return resultat


@routeur.get("/{version}/telecharger")
async def telecharger(
    version: str,
    request: Request,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> dict:
    """Télécharge un paquet signé pour une officine activée et licenciée."""
    officine = _verifier_officine_signee(request, conn)

    paquet = paquets_module.obtenir_paquet(conn, version)
    if paquet is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Paquet introuvable.",
        )
    if paquet["retire_le"]:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Paquet retiré.",
        )

    dossier = paquets_module._chemin_paquet(version)
    archive_path = dossier / "paquet.tar.gz"
    manifeste_path = dossier / "manifeste.json"
    if not archive_path.exists() or not manifeste_path.exists():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Fichiers du paquet manquants.",
        )

    archive_bytes = archive_path.read_bytes()
    manifeste_bytes = manifeste_path.read_bytes()

    # Vérification de cohérence : empreinte et signature.
    if not paquets_module.empreinte_archive_valide(
        archive_path, paquet["empreinte_archive"]
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Empreinte de l'archive invalide.",
        )
    if not paquets_module.verifier_signature(
        manifeste_bytes, paquet["signature_manifeste"]
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Signature du manifeste invalide.",
        )

    return {
        "version": paquet["version"],
        "manifeste": paquet,
        "archive_base64": base64.b64encode(archive_bytes).decode("ascii"),
    }
