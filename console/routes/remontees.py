"""Réception des remontées signées (SA-10, SA-11).

La console ne stocke que les remontées autorisées : ``sante``, ``sauvegarde``,
``audit`` et ``mise_a_jour`` (liste blanche du plan §8.1) d'une officine dont
la licence est active et non expirée. Une même clé d'idempotence ne crée qu'une
seule ligne ; le rejeu renvoie la même réponse 200.

En-têtes attendus :

- ``X-Officine-Id`` : UUID public de l'officine ;
- ``X-Horodatage`` : secondes Unix ;
- ``X-Nnonce`` : UUID ;
- ``X-Signature`` : signature Ed25519 base64 de la chaîne canonique.

La réponse porte ``X-Signature-Console``, calculée avec les mêmes méthode,
chemin, horodatage et nonce, et l'empreinte du corps de la réponse.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from .. import cles, consentements, maintenance_console, nonces, parc, signature
from ..base_donnees import transaction
from ..dependances import obtenir_connexion
from .auth import operateur_courant

routeur = APIRouter(prefix="/api", tags=["remontées"])

MESSAGE_401 = signature.MESSAGE_401
MESSAGE_LICENCE = "Licence suspendue."
MESSAGE_CONSENTEMENT = "Consentement requis ou expiré."
TYPES_ACCEPTES: tuple[str, ...] = (
    "sante",
    "sauvegarde",
    "audit",
    "mise_a_jour",
    "maintenance",
    "consentement",
)


def _entete(request: Request, nom: str) -> str:
    valeur = request.headers.get(nom, "").strip()
    if not valeur:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_401,
        )
    return valeur


def _enregistrer_remontee(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    cle_idempotence: str,
    type_remontee: str,
    corps: bytes,
    empreinte_corps: str,
) -> None:
    try:
        conn.execute(
            "INSERT INTO remontees "
            "(officine_id, cle_idempotence, type, charge_json, empreinte_corps) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                int(officine_id),
                cle_idempotence,
                type_remontee,
                corps.decode("utf-8"),
                empreinte_corps,
            ),
        )
    except sqlite3.IntegrityError:
        # Rejeu : la remontée existe déjà.
        pass


def _enregistrer_copie_journal(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    charge: dict,
) -> None:
    journal_id = charge.get("journal_id")
    if not isinstance(journal_id, int):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le journal_id doit être un entier.",
        )
    action = str(charge.get("action", ""))
    details = str(charge.get("details", ""))
    if action not in consentements.LISTE_BLANCHE_AUDIT:
        categorie = consentements.categorie_requise(action, details)
        if categorie is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Action non autorisée sans consentement.",
            )
        if not consentements.consentement_actif(conn, officine_id, categorie):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=MESSAGE_CONSENTEMENT,
            )
    try:
        conn.execute(
            "INSERT INTO copies_journal "
            "(officine_id, journal_id, auteur, action, details) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                int(officine_id),
                journal_id,
                str(charge.get("auteur", "")),
                str(charge.get("action", "")),
                str(charge.get("details", "")),
            ),
        )
    except sqlite3.IntegrityError:
        # Rejeu : la copie existe déjà.
        pass


def _deploiement_depuis_charge(
    charge: dict,
) -> tuple[str, str, str]:
    """Valide la charge publique et renvoie version, statut, code."""
    version = str(charge.get("version", "")).strip()
    statut = str(charge.get("statut", "")).strip()
    code = str(charge.get("code", "")).strip()
    if not version:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La version de mise à jour est obligatoire.",
        )
    if statut not in parc.STATUTS_DEPLOIEMENT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le statut de mise à jour est invalide.",
        )
    if code not in parc.CODES_DEPLOIEMENT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le code de mise à jour est invalide.",
        )
    return version, statut, code


@routeur.post("/remontees")
async def recevoir_remontee(
    request: Request,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
) -> Response:
    """Vérifie la signature, la licence, le nonce, puis enregistre la remontée."""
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

    # Une licence suspendue ou expirée continue de recevoir les remontées
    # techniques : la réponse signée porte l'état, que l'officine applique.
    # Seule une officine sans aucune licence est refusée.
    licence_officine = parc.etat_licence(conn, officine["id"])
    if licence_officine is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_LICENCE,
        )

    try:
        charge = json.loads(corps.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le corps doit être un JSON valide.",
        ) from exc

    if not isinstance(charge, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le corps doit être un objet JSON.",
        )

    type_remontee = str(charge.get("type", "")).strip()
    if type_remontee not in TYPES_ACCEPTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Type de remontée non accepté : {type_remontee!r}.",
        )

    cle_idempotence = str(charge.get("cle_idempotence", "")).strip()
    try:
        cle_idempotence = str(uuid.UUID(cle_idempotence))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La clé d'idempotence doit être un UUID.",
        ) from exc

    # Le nonce n'est consommé qu'après une signature et une licence valides :
    # une tentative falsifiée ne peut pas griller le nonce d'une requête légitime.
    maintenant = int(time.time())
    empreinte_corps = hashlib.sha256(corps).hexdigest()

    with transaction(conn):
        if not nonces.enregistrer(conn, officine["id"], nonce, maintenant):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=MESSAGE_401,
            )
        nonces.purger(conn, maintenant)

        if type_remontee == "audit":
            _enregistrer_copie_journal(
                conn, officine_id=int(officine["id"]), charge=charge
            )
        elif type_remontee == "consentement":
            consentements.traiter_remontee(
                conn, officine_id=int(officine["id"]), charge=charge
            )
            _enregistrer_remontee(
                conn,
                officine_id=officine["id"],
                cle_idempotence=cle_idempotence,
                type_remontee=type_remontee,
                corps=corps,
                empreinte_corps=empreinte_corps,
            )
        elif type_remontee == "maintenance":
            maintenance_console.traiter_remontee(
                conn, officine_id=int(officine["id"]), charge=charge
            )
            _enregistrer_remontee(
                conn,
                officine_id=officine["id"],
                cle_idempotence=cle_idempotence,
                type_remontee=type_remontee,
                corps=corps,
                empreinte_corps=empreinte_corps,
            )
        elif type_remontee == "mise_a_jour":
            version, statut, code = _deploiement_depuis_charge(charge)
            _enregistrer_remontee(
                conn,
                officine_id=officine["id"],
                cle_idempotence=cle_idempotence,
                type_remontee=type_remontee,
                corps=corps,
                empreinte_corps=empreinte_corps,
            )
            parc.enregistrer_deploiement_sans_commit(
                conn,
                officine_id=int(officine["id"]),
                cle_idempotence=cle_idempotence,
                version=version,
                statut=statut,
                code=code,
            )
        else:
            _enregistrer_remontee(
                conn,
                officine_id=int(officine["id"]),
                cle_idempotence=cle_idempotence,
                type_remontee=type_remontee,
                corps=corps,
                empreinte_corps=empreinte_corps,
            )

    corps_reponse = json.dumps(
        {
            "recu": True,
            "cle_idempotence": cle_idempotence,
            "licence": licence_officine,
        },
        ensure_ascii=False,
        separators=(",", ":"),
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


@routeur.get("/journal/{id_public}")
def lire_journal_officine(
    id_public: str,
    conn: sqlite3.Connection = Depends(obtenir_connexion),
    _operateur: dict = Depends(operateur_courant),
) -> list[dict]:
    """Copies filtrées du journal d'une officine (lecture seule)."""
    officine = parc.obtenir_officine(conn, id_public)
    if officine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Officine inconnue.",
        )
    lignes = conn.execute(
        "SELECT id, journal_id, auteur, action, details, recu_le "
        "FROM copies_journal WHERE officine_id = ? ORDER BY recu_le DESC",
        (int(officine["id"]),),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]
