"""Dépendances partagées des routes de la console (SA-08)."""
from __future__ import annotations

from . import base_donnees


def obtenir_connexion():
    """Une connexion SQLite propre à la requête, fermée à la fin."""
    conn = base_donnees.connexion()
    try:
        yield conn
    finally:
        conn.close()
