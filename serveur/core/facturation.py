"""Facturation normalisée (MECeF local).

Chaque vente validée reçoit un numéro de facture unique et séquentiel par
année : F-AAAA-NNNNNNNNN (ex. F-2026-000000042).

⚠ Le format exact du numéro normalisé est confirmé lors de l'immatriculation
de l'établissement auprès de l'administration fiscale (mécanisme MECeF) ;
seul le préfixe/masque est à adapter ici (voir config.py et le plan §14).
"""
from __future__ import annotations

import sqlite3

from . import config


def prochain_numero_facture(conn: sqlite3.Connection, annee: str) -> str:
    """Réserve la séquence suivante de l'année et renvoie le numéro normalisé."""
    ligne = conn.execute(
        "SELECT valeur FROM compteurs WHERE cle = ?", (f"facture-{annee}",)
    ).fetchone()
    valeur = (ligne["valeur"] if ligne else 0) + 1
    conn.execute(
        "INSERT INTO compteurs (cle, valeur) VALUES (?, ?) "
        "ON CONFLICT(cle) DO UPDATE SET valeur = excluded.valeur",
        (f"facture-{annee}", valeur),
    )
    return f"{config.FACTURE_PREFIXE}-{annee}-{valeur:09d}"


def creer_facture_sans_commit(conn: sqlite3.Connection, vente_id: int, annee: str) -> str:
    """Crée la facture d'une vente (dans la transaction en cours) et renvoie son numéro."""
    numero = prochain_numero_facture(conn, annee)
    conn.execute(
        "INSERT INTO factures (vente_id, numero) VALUES (?, ?)",
        (vente_id, numero),
    )
    return numero


def obtenir_facture(conn: sqlite3.Connection, vente_id: int) -> dict | None:
    ligne = conn.execute(
        "SELECT * FROM factures WHERE vente_id = ?", (vente_id,)
    ).fetchone()
    return dict(ligne) if ligne else None
