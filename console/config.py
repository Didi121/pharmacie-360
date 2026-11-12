"""Configuration de la console Super admin (SA-06).

La console a sa propre base, son propre secret et son propre mode. Elle ne lit
pas le `.env` de la caisse : seul `console/.env` est chargé.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

DOSSIER_CONSOLE = Path(__file__).resolve().parent

# Charge uniquement console/.env (les variables déjà présentes priment).
load_dotenv(DOSSIER_CONSOLE / ".env")

# Base SQLite de la console : jamais celle de la pharmacie.
CHEMIN_BASE = Path(
    os.getenv("CONSOLE_BASE", str(DOSSIER_CONSOLE / "data" / "console.db"))
).expanduser()

# « dev » tolère le secret de développement ; « prod » exige CONSOLE_SECRET.
MODE = os.getenv("CONSOLE_MODE", "dev").lower()

# Secret de signature des jetons. Valeur de développement uniquement : en
# production, CONSOLE_SECRET doit être défini dans console/.env.
SECRET = os.getenv("CONSOLE_SECRET", "console-secret-de-developpement-a-changer")

DUREE_JETON_S = int(os.getenv("CONSOLE_DUREE_JETON", "43200"))  # 12 heures
COUT_BCRYPT = int(os.getenv("CONSOLE_COUT_BCRYPT", "12"))


def verifier_secret() -> None:
    """Refuse un secret absent en production ou trop court partout.

    Même idée que `serveur/main.py` : le mode prod exige une variable
    d'environnement explicite, et la longueur minimale est de 32 caractères.
    """
    if MODE not in ("dev", "prod"):
        raise RuntimeError("CONSOLE_MODE doit valoir « dev » ou « prod ».")
    if MODE == "prod" and not os.environ.get("CONSOLE_SECRET"):
        raise RuntimeError(
            "CONSOLE_MODE=prod exige CONSOLE_SECRET dans console/.env "
            "(32 caractères minimum)."
        )
    if len(SECRET) < 32:
        raise RuntimeError("CONSOLE_SECRET trop court (32 caractères minimum).")
