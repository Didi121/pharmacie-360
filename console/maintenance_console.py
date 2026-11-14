"""Sessions d'accès maintenance côté console (SA-17)."""
from __future__ import annotations

import base64
import hashlib
import sqlite3
from datetime import datetime, timezone

from cryptography.fernet import Fernet, InvalidToken

from . import config
from .base_donnees import transaction


def _cle_fernet() -> Fernet:
    cle = base64.urlsafe_b64encode(
        hashlib.sha256(config.SECRET.encode("utf-8")).digest()
    )
    return Fernet(cle)


def dechiffrer_jeton(jeton_chiffre: str) -> str:
    """Récupère le jeton offert par l'officine ; lève ``InvalidToken`` si invalide."""
    return _cle_fernet().decrypt(jeton_chiffre.encode("ascii")).decode("utf-8")


def traiter_remontee(
    conn: sqlite3.Connection,
    *,
    officine_id: int,
    charge: dict,
    operateur: str = "",
) -> None:
    """Met à jour la session maintenance depuis une remontée signée."""
    evenement = str(charge.get("evenement", "")).strip()
    if evenement not in ("ouverture", "fermeture"):
        raise ValueError("Événement maintenance inconnu.")

    acces_id = charge.get("acces_officine_id")
    if not isinstance(acces_id, int):
        raise ValueError("acces_officine_id invalide.")

    motif = str(charge.get("motif", "")).strip()
    expire_le = str(charge.get("expire_le", "")).strip()
    empreinte = str(charge.get("empreinte_jeton", "")).strip()

    if evenement == "ouverture":
        jeton_chiffre = str(charge.get("jeton_chiffre", "")).strip()
        if not jeton_chiffre:
            raise ValueError("jeton_chiffre requis à l'ouverture.")
        dechiffrer_jeton(jeton_chiffre)  # valide avant stockage
        with transaction(conn):
            conn.execute(
                "UPDATE acces_maintenance SET ferme_le = datetime('now') "
                "WHERE officine_id = ? AND ferme_le = ''",
                (officine_id,),
            )
            conn.execute(
                """
                INSERT INTO acces_maintenance
                (officine_id, acces_officine_id, motif, expire_le,
                 empreinte_jeton, jeton_chiffre)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(officine_id, acces_officine_id) DO UPDATE SET
                    motif = excluded.motif,
                    expire_le = excluded.expire_le,
                    empreinte_jeton = excluded.empreinte_jeton,
                    jeton_chiffre = excluded.jeton_chiffre,
                    ferme_le = '',
                    ouvert_le = datetime('now')
                """,
                (officine_id, acces_id, motif, expire_le, empreinte, jeton_chiffre),
            )
            conn.execute(
                "INSERT INTO journal_console (operateur, action, cible, details) "
                "VALUES (?, 'maintenance_ouverte', ?, ?)",
                (
                    operateur or "officine",
                    str(acces_id),
                    f"Motif : {motif} ; expire {expire_le} ; empreinte {empreinte[:12]}…",
                ),
            )
    else:
        with transaction(conn):
            conn.execute(
                """
                UPDATE acces_maintenance
                SET ferme_le = datetime('now'), jeton_chiffre = ''
                WHERE officine_id = ? AND acces_officine_id = ? AND ferme_le = ''
                """,
                (officine_id, acces_id),
            )
            conn.execute(
                "INSERT INTO journal_console (operateur, action, cible, details) "
                "VALUES (?, 'maintenance_fermee', ?, ?)",
                (
                    operateur or "officine",
                    str(acces_id),
                    f"Empreinte {empreinte[:12]}…",
                ),
            )


def session_active(conn: sqlite3.Connection, officine_id: int) -> sqlite3.Row | None:
    """Session ouverte et non expirée, ou ``None``."""
    ligne = conn.execute(
        """
        SELECT * FROM acces_maintenance
        WHERE officine_id = ? AND ferme_le = ''
        ORDER BY id DESC LIMIT 1
        """,
        (officine_id,),
    ).fetchone()
    if ligne is None:
        return None
    expire = str(ligne["expire_le"]).strip()
    try:
        fin = datetime.strptime(expire, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None
    if datetime.now(timezone.utc) >= fin:
        return None
    if not str(ligne["jeton_chiffre"]).strip():
        return None
    return ligne


def jeton_actif(conn: sqlite3.Connection, officine_id: int) -> str | None:
    """Jeton en clair si une session est active."""
    ligne = session_active(conn, officine_id)
    if ligne is None:
        return None
    try:
        return dechiffrer_jeton(str(ligne["jeton_chiffre"]))
    except InvalidToken:
        return None