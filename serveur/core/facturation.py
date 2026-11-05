"""Facturation interne (compteur local, pas de MECeF).

Chaque vente validée reçoit un numéro de facture interne unique et
séquentiel par année : F-AAAA-NNNNNNNNN (ex. F-2026-000000042). Ce n'est
PAS une facture normalisée MECeF : pas d'IFU, de NIM, de code SECeF ni de
QR tant que l'API DGI n'est pas branchée (voir plan-pharmacie.md §14).

À l'annulation d'une vente, un avoir A-AAAA-NNNNNNNNN est créé, lié à la
facture annulée. Sa séquence est distincte : le numéro de l'avoir n'est
jamais celui de la facture.
"""
from __future__ import annotations

import sqlite3

from . import config


def _prochain_numero(conn: sqlite3.Connection, cle: str, prefixe: str, annee: str) -> str:
    """Réserve la valeur suivante d'un compteur annuel et renvoie le numéro complet.

    L'incrément est atomique : un seul UPDATE ... RETURNING, sans lire la valeur
    d'abord. Deux caisses qui facturent en même temps ne peuvent donc pas
    recevoir le même numéro (l'ancien lire-puis-écrire le permettait : chacune
    lisait la même valeur avant d'écrire).
    """
    # La clé n'existe peut-être pas encore : on la crée sans écraser une valeur
    # existante (INSERT OR IGNORE), puis on incrémente en une seule opération.
    conn.execute("INSERT OR IGNORE INTO compteurs (cle, valeur) VALUES (?, 0)", (cle,))
    ligne = conn.execute(
        "UPDATE compteurs SET valeur = valeur + 1 WHERE cle = ? RETURNING valeur",
        (cle,),
    ).fetchone()
    return f"{prefixe}-{annee}-{ligne['valeur']:09d}"


def prochain_numero_facture(conn: sqlite3.Connection, annee: str) -> str:
    """Réserve la séquence suivante de l'année et renvoie le numéro de facture interne."""
    return _prochain_numero(conn, f"facture-{annee}", config.FACTURE_PREFIXE, annee)


def prochain_numero_avoir(conn: sqlite3.Connection, annee: str) -> str:
    """Réserve la séquence d'avoirs suivante de l'année et renvoie son numéro.

    Séquence distincte de celle des factures : A-AAAA-NNNNNNNNN ne réutilise
    jamais le numéro de la facture annulée.
    """
    return _prochain_numero(conn, f"avoir-{annee}", config.AVOIR_PREFIXE, annee)


def creer_facture_sans_commit(conn: sqlite3.Connection, vente_id: int, annee: str) -> str:
    """Crée la facture d'une vente (dans la transaction en cours) et renvoie son numéro."""
    numero = prochain_numero_facture(conn, annee)
    conn.execute(
        "INSERT INTO factures (vente_id, numero) VALUES (?, ?)",
        (vente_id, numero),
    )
    return numero


def creer_avoir_sans_commit(conn: sqlite3.Connection, facture_id: int, annee: str) -> str:
    """Crée l'avoir d'une facture annulée (dans la transaction en cours).

    L'avoir est lié à la facture (facture_id) : au plus un avoir par
    facture, car une vente ne s'annule qu'une fois.
    """
    numero = prochain_numero_avoir(conn, annee)
    conn.execute(
        "INSERT INTO avoirs (facture_id, numero) VALUES (?, ?)",
        (facture_id, numero),
    )
    return numero


def obtenir_facture(conn: sqlite3.Connection, vente_id: int) -> dict | None:
    ligne = conn.execute(
        "SELECT * FROM factures WHERE vente_id = ?", (vente_id,)
    ).fetchone()
    return dict(ligne) if ligne else None


def obtenir_avoir(conn: sqlite3.Connection, facture_id: int) -> dict | None:
    """L'avoir d'une facture, s'il existe (une facture annulée a le sien)."""
    ligne = conn.execute(
        "SELECT * FROM avoirs WHERE facture_id = ?", (facture_id,)
    ).fetchone()
    return dict(ligne) if ligne else None
