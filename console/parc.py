"""Parc d'officines, licences et journal de la console (SA-07).

La console ne stocke que le technique : identité publique des officines,
empreintes de licences et journal des gestes du Super admin. Aucune vente,
aucun client, aucun prix de la caisse.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from . import cles
from .base_donnees import transaction

# Alphabet sans caractères ambigus (plan §11.1) : ni I, ni O, ni 0, ni 1.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FORMAT_CLE = re.compile(
    rf"^P360-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}$"
)
FORMULES = ("essai", "annuelle")
STATUTS = ("active", "suspendue", "expiree")
STATUTS_DEPLOIEMENT = (
    "propose",
    "telecharge",
    "reussi",
    "echec",
    "retour_arriere",
)
CODES_DEPLOIEMENT = (
    "",
    "ok",
    "signature_invalide",
    "archive_invalide",
    "migration_echouee",
    "sante_echouee",
    "echec",
)


class ErreurParc(Exception):
    """Donnée de parc invalide (officine, licence ou journal)."""


def _valider_id_public(id_public: str) -> str:
    try:
        return str(uuid.UUID(str(id_public).strip()))
    except (AttributeError, ValueError) as exc:
        raise ErreurParc("L'identifiant public doit être un UUID.") from exc


def creer_officine(
    conn: sqlite3.Connection,
    id_public: str,
    nom: str,
    ville: str = "",
) -> int:
    """Crée une officine et renvoie son identifiant local."""
    id_public = _valider_id_public(id_public)
    nom = str(nom or "").strip()
    ville = str(ville or "").strip()
    if not nom:
        raise ErreurParc("Le nom de l'officine est obligatoire.")
    if len(nom) > 120:
        raise ErreurParc("Le nom de l'officine est trop long (120 caractères maximum).")
    if len(ville) > 120:
        raise ErreurParc("La ville de l'officine est trop longue (120 caractères maximum).")
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO officines (id_public, nom, ville) VALUES (?, ?, ?)",
                (id_public, nom, ville),
            )
        return int(curseur.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise ErreurParc(
            "Une officine porte déjà cet identifiant public."
        ) from exc


def lister_officines(conn: sqlite3.Connection) -> list[dict]:
    """Toutes les officines, sans aucune donnée métier de la caisse."""
    lignes = conn.execute(
        "SELECT id, id_public, nom, ville, cree_le FROM officines ORDER BY id"
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def obtenir_officine(conn: sqlite3.Connection, id_public: str) -> dict | None:
    """Une officine par son identifiant public (UUID), ou None."""
    identifiant = _valider_id_public(id_public)
    ligne = conn.execute(
        "SELECT id, id_public, nom, ville, cle_publique, cree_le "
        "FROM officines WHERE id_public = ?",
        (identifiant,),
    ).fetchone()
    return dict(ligne) if ligne is not None else None


def licence_pour_officine(conn: sqlite3.Connection, officine_id: int) -> dict | None:
    """La licence active et non expirée d'une officine, ou None."""
    ligne = conn.execute(
        "SELECT id, statut, formule, expire_le "
        "FROM licences "
        "WHERE officine_id = ? AND statut = 'active' AND expire_le >= date('now') "
        "ORDER BY id DESC LIMIT 1",
        (int(officine_id),),
    ).fetchone()
    return dict(ligne) if ligne is not None else None


def derniere_licence(
    conn: sqlite3.Connection, officine_id: int
) -> dict | None:
    """La dernière licence émise pour une officine, quel que soit son statut."""
    ligne = conn.execute(
        "SELECT id, statut, formule, expire_le "
        "FROM licences WHERE officine_id = ? ORDER BY id DESC LIMIT 1",
        (int(officine_id),),
    ).fetchone()
    return dict(ligne) if ligne is not None else None


def _date_porto_novo() -> str:
    return datetime.now(timezone.utc).astimezone(
        ZoneInfo("Africa/Porto-Novo")
    ).date().isoformat()


def etat_licence(
    conn: sqlite3.Connection, officine_id: int
) -> dict | None:
    """L'état public d'une licence : active, suspendue ou expirée.

    Une licence active dont la date est atteinte est annoncée ``expiree`` :
    l'écran console ne prétend pas qu'une officine peut encore vendre.
    """
    licence = derniere_licence(conn, officine_id)
    if licence is None:
        return None
    statut = licence["statut"]
    if statut == "active" and licence["expire_le"] <= _date_porto_novo():
        statut = "expiree"
    return {
        "statut": statut,
        "formule": licence["formule"],
        "expire_le": licence["expire_le"],
    }


def _valider_motif(motif: str) -> str:
    texte = str(motif or "").strip()
    if not texte:
        raise ErreurParc(
            "Le motif de suspension ou de rétablissement est obligatoire."
        )
    if len(texte) > 500:
        raise ErreurParc("Le motif est trop long (500 caractères maximum).")
    return texte


def _changer_statut_licence(
    conn: sqlite3.Connection,
    officine_id: int,
    *,
    statut: str,
    motif: str,
    operateur: str,
    action: str,
) -> dict:
    """Suspend ou rétablit la dernière licence, puis journalise le geste."""
    motif = _valider_motif(motif)
    operateur = _valider_operateur(operateur)
    officine = conn.execute(
        "SELECT id, id_public FROM officines WHERE id = ?", (int(officine_id),)
    ).fetchone()
    if officine is None:
        raise ErreurParc("Officine inconnue.")
    licence = derniere_licence(conn, officine_id)
    if licence is None:
        raise ErreurParc("Cette officine n'a aucune licence à modifier.")
    with transaction(conn):
        conn.execute(
            "UPDATE licences SET statut = ? WHERE id = ?",
            (statut, int(licence["id"])),
        )
        _journaliser_sans_commit(
            conn,
            operateur=operateur,
            action=action,
            cible=officine["id_public"],
            details=f"Motif : {motif}",
        )
    etat = etat_licence(conn, officine_id)
    assert etat is not None
    return etat


def suspendre_licence(
    conn: sqlite3.Connection,
    officine_id: int,
    *,
    motif: str,
    operateur: str,
) -> dict:
    """Suspend la licence d'une officine (motif obligatoire, journalisé)."""
    return _changer_statut_licence(
        conn,
        officine_id,
        statut="suspendue",
        motif=motif,
        operateur=operateur,
        action="licence_suspendue",
    )


def retablir_licence(
    conn: sqlite3.Connection,
    officine_id: int,
    *,
    motif: str,
    operateur: str,
) -> dict:
    """Rétablit une licence suspendue (motif obligatoire, journalisé)."""
    return _changer_statut_licence(
        conn,
        officine_id,
        statut="active",
        motif=motif,
        operateur=operateur,
        action="licence_retablie",
    )


def _derniere_remontee(
    conn: sqlite3.Connection, officine_id: int, type_remontee: str
) -> dict | None:
    ligne = conn.execute(
        "SELECT recu_le, charge_json "
        "FROM remontees "
        "WHERE officine_id = ? AND type = ? "
        "ORDER BY recu_le DESC LIMIT 1",
        (int(officine_id), type_remontee),
    ).fetchone()
    if ligne is None:
        return None
    charge = {}
    try:
        charge = json.loads(ligne["charge_json"])
    except Exception:
        pass
    return {"recu_le": ligne["recu_le"], "charge": charge}


def _derniere_deploiement(
    conn: sqlite3.Connection, officine_id: int
) -> dict:
    """Dernier compte-rendu de mise à jour, sans texte d'exception."""
    ligne = conn.execute(
        "SELECT version, statut, code, recu_le "
        "FROM deploiements "
        "WHERE officine_id = ? "
        "ORDER BY recu_le DESC, id DESC LIMIT 1",
        (int(officine_id),),
    ).fetchone()
    if ligne is None:
        return {"version": "", "statut": "", "code": "", "recu_le": ""}
    return dict(ligne)


def resume_officines(conn: sqlite3.Connection) -> list[dict]:
    """Vue technique du parc pour l'écran Super admin.

    Ne renvoie jamais de prix, de client, de patient ni de registre.
    """
    officines = lister_officines(conn)
    resultats = []
    for off in officines:
        licence_active = etat_licence(conn, off["id"])
        sante = _derniere_remontee(conn, off["id"], "sante")
        sauvegarde = _derniere_remontee(conn, off["id"], "sauvegarde")
        deploiement = _derniere_deploiement(conn, off["id"])
        nb_copies = conn.execute(
            "SELECT COUNT(*) FROM copies_journal WHERE officine_id = ?",
            (int(off["id"]),),
        ).fetchone()[0]
        resultats.append(
            {
                "id_public": off["id_public"],
                "nom": off["nom"],
                "ville": off["ville"],
                "licence": {
                    "statut": licence_active["statut"] if licence_active else "aucune",
                    "formule": (
                        licence_active["formule"] if licence_active else ""
                    ),
                    "expire_le": (
                        licence_active["expire_le"] if licence_active else ""
                    ),
                },
                "derniere_sante": sante["recu_le"] if sante else "",
                "derniere_sauvegarde": {
                    "recu_le": sauvegarde["recu_le"] if sauvegarde else "",
                    "succes": bool(
                        sauvegarde["charge"].get("succes", 0)
                    ) if sauvegarde else False,
                },
                "derniere_mise_a_jour": deploiement,
                "nb_copies_journal": nb_copies,
            }
        )
    return resultats


def _valider_deploiement(
    *,
    cle_idempotence: str,
    version: str,
    statut: str,
    code: str,
) -> tuple[str, str, str, str]:
    try:
        cle = str(uuid.UUID(str(cle_idempotence)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ErreurParc(
            "La clé d'idempotence du déploiement doit être un UUID."
        ) from exc
    version = str(version or "").strip()
    if not version or len(version) > 64:
        raise ErreurParc("La version du déploiement est invalide.")
    statut = str(statut or "").strip()
    if statut not in STATUTS_DEPLOIEMENT:
        raise ErreurParc("Le statut du déploiement est invalide.")
    code = str(code or "").strip()
    if code not in CODES_DEPLOIEMENT:
        raise ErreurParc("Le code du déploiement est invalide.")
    return cle, version, statut, code


def enregistrer_deploiement_sans_commit(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    cle_idempotence: str,
    version: str,
    statut: str,
    code: str,
) -> dict:
    """Enregistre un compte-rendu, ou renvoie celui du rejeu."""
    cle, version, statut, code = _valider_deploiement(
        cle_idempotence=cle_idempotence,
        version=version,
        statut=statut,
        code=code,
    )
    conn.execute(
        """
        INSERT INTO deploiements
            (officine_id, cle_idempotence, version, statut, code)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(officine_id, cle_idempotence) DO NOTHING
        """,
        (int(officine_id), cle, version, statut, code),
    )
    ligne = conn.execute(
        "SELECT * FROM deploiements "
        "WHERE officine_id = ? AND cle_idempotence = ?",
        (int(officine_id), cle),
    ).fetchone()
    assert ligne is not None
    return dict(ligne)


def enregistrer_deploiement(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    cle_idempotence: str,
    version: str,
    statut: str,
    code: str,
) -> dict:
    """Enregistre un compte-rendu dans sa propre transaction."""
    with transaction(conn):
        return enregistrer_deploiement_sans_commit(
            conn,
            officine_id=officine_id,
            cle_idempotence=cle_idempotence,
            version=version,
            statut=statut,
            code=code,
        )


def enregistrer_cle_publique(
    conn: sqlite3.Connection, officine_id: int, cle_publique: str
) -> None:
    """Épingle la clé publique Ed25519 d'une officine (activation).

    La valeur est validée puis stockée sous sa forme base64 canonique.
    """
    cle = cles.encoder_cle_publique(cles.decoder_cle_publique(cle_publique))
    with transaction(conn):
        ligne = conn.execute(
            "SELECT cle_publique FROM officines WHERE id = ?",
            (int(officine_id),),
        ).fetchone()
        if ligne is None:
            raise ErreurParc("Officine inconnue.")
        existante = ligne["cle_publique"]
        if existante and existante != cle:
            raise ErreurParc(
                "Une clé publique est déjà épinglée pour cette officine."
            )
        conn.execute(
            "UPDATE officines SET cle_publique = ? WHERE id = ?",
            (cle, int(officine_id)),
        )


def generer_cle() -> str:
    """Une clé `P360-XXXX-XXXX-XXXX` tirée avec `secrets`."""
    groupes = [
        "".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3)
    ]
    return "P360-" + "-".join(groupes)


def empreinte_cle(cle: str) -> str:
    """Empreinte SHA-256 de la clé, dans sa forme affichée canonique."""
    return hashlib.sha256((cle or "").strip().upper().encode("utf-8")).hexdigest()


def _valider_formule(formule: str) -> str:
    if formule not in FORMULES:
        raise ErreurParc("La formule doit valoir « essai » ou « annuelle ».")
    return formule


def _valider_expiration(expire_le: str) -> str:
    try:
        date.fromisoformat(str(expire_le).strip())
    except ValueError as exc:
        raise ErreurParc(
            "La date d'expiration doit être au format AAAA-MM-JJ."
        ) from exc
    return str(expire_le).strip()


def _valider_operateur(operateur: str) -> str:
    nom = str(operateur or "").strip()
    if not nom:
        raise ErreurParc("L'opérateur qui émet la licence est obligatoire.")
    return nom


def _journaliser_sans_commit(
    conn: sqlite3.Connection,
    *,
    operateur: str,
    action: str,
    cible: str | None = None,
    details: str | None = None,
) -> int:
    """Écrit une ligne du journal ; l'appelant tient la transaction."""
    curseur = conn.execute(
        "INSERT INTO journal_console (operateur, action, cible, details) "
        "VALUES (?, ?, ?, ?)",
        (operateur, action, cible, details),
    )
    return int(curseur.lastrowid)


def journaliser(
    conn: sqlite3.Connection,
    *,
    operateur: str,
    action: str,
    cible: str | None = None,
    details: str | None = None,
) -> int:
    """Journalise un geste du Super admin (jamais de clé en clair)."""
    operateur = _valider_operateur(operateur)
    action = str(action or "").strip()
    if not action:
        raise ErreurParc("L'action du journal est obligatoire.")
    with transaction(conn):
        return _journaliser_sans_commit(
            conn,
            operateur=operateur,
            action=action,
            cible=cible,
            details=details,
        )


def emettre_licence(
    conn: sqlite3.Connection,
    officine_id: int,
    *,
    formule: str,
    expire_le: str,
    operateur: str,
) -> tuple[int, str]:
    """Émet une licence et renvoie (identifiant, clé en clair).

    La clé en clair n'est renvoyée qu'à cet appel : la base ne garde que son
    empreinte SHA-256 et ses 4 derniers caractères pour l'affichage.
    """
    formule = _valider_formule(formule)
    expire_le = _valider_expiration(expire_le)
    operateur = _valider_operateur(operateur)
    if (
        conn.execute(
            "SELECT 1 FROM officines WHERE id = ?", (officine_id,)
        ).fetchone()
        is None
    ):
        raise ErreurParc("Officine inconnue.")

    cle = generer_cle()
    empreinte = empreinte_cle(cle)
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO licences "
                "(officine_id, cle_empreinte, cle_apercu, formule, expire_le) "
                "VALUES (?, ?, ?, ?, ?)",
                (officine_id, empreinte, cle[-4:], formule, expire_le),
            )
            licence_id = int(curseur.lastrowid)
            _journaliser_sans_commit(
                conn,
                operateur=operateur,
                action="emission_licence",
                cible=f"licence:{licence_id}",
                details=(
                    f"Licence {formule} émise pour l'officine {officine_id}, "
                    f"expiration {expire_le}."
                ),
            )
        return licence_id, cle
    except sqlite3.IntegrityError as exc:
        raise ErreurParc(
            "Cette empreinte de licence existe déjà ; réessayez."
        ) from exc
