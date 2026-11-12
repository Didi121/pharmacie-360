"""Réception des remontées signées (SA-08).

Aucune donnée métier n'est encore stockée ici : SA-10 ouvrira la boîte de
réception. Ce ticket vérifie la signature Ed25519, l'horodatage et le nonce,
puis signe la réponse avec la clé de la console.

En-têtes attendus :

- ``X-Officine-Id`` : UUID public de l'officine ;
- ``X-Horodatage`` : secondes Unix ;
- ``X-Nonce`` : UUID ;
- ``X-Signature`` : signature Ed25519 base64 de la chaîne canonique.

La réponse porte ``X-Signature-Console``, calculée avec les mêmes méthode,
chemin, horodatage et nonce, et l'empreinte du corps de la réponse.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from .. import cles, nonces, parc, signature
from ..base_donnees import transaction
from ..dependances import obtenir_connexion

routeur = APIRouter(prefix="/api", tags=["remontées"])

MESSAGE_401 = signature.MESSAGE_401


def _entete(request: Request, nom: str) -> str:
    valeur = request.headers.get(nom, "").strip()
    if not valeur:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )
    return valeur


@routeur.post("/remontees")
async def recevoir_remontee(
    request: Request,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> Response:
    """Vérifie la signature, l'heure et le nonce, puis signe la réponse."""
    corps = await request.body()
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

    # Le nonce n'est consommé qu'après une signature valide : une tentative
    # falsifiée ne peut pas griller le nonce d'une requête légitime.
    maintenant = int(time.time())
    with transaction(conn):
        if not nonces.enregistrer(conn, officine["id"], nonce, maintenant):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=MESSAGE_401,
            )
        nonces.purger(conn, maintenant)

    corps_reponse = json.dumps(
        {"recu": True}, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    signature_reponse = signature.signer(
        cles.charger_ou_creer_cle_privee(),
        request.method,
        request.url.path,
        horodatage_brut,
        nonce_brut,
        corps_reponse,
    )
    return Response(
        content=corps_reponse,
        media_type="application/json",
        headers={"X-Signature-Console": signature_reponse},
    )
