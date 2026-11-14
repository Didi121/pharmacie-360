"""Configuration de la console Super admin (SA-06).

La console a sa propre base, son propre secret et son propre mode. Elle ne lit
pas le `.env` de la caisse : seul `console/.env` est chargé.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

DOSSIER_CONSOLE = Path(__file__).resolve().parent

# Racine du code source versionné (parent de console/). Utilisée pour construire
# les archives de mise à jour. Surchargeable pour les tests.
RACINE_CODE = Path(
    os.getenv("CONSOLE_RACINE_CODE", str(DOSSIER_CONSOLE.parent))
).expanduser()

# Charge uniquement console/.env (les variables déjà présentes priment).
load_dotenv(DOSSIER_CONSOLE / ".env")

# Base SQLite de la console : jamais celle de la pharmacie.
CHEMIN_BASE = Path(
    os.getenv("CONSOLE_BASE", str(DOSSIER_CONSOLE / "data" / "console.db"))
).expanduser()

# Clé privée Ed25519 de la console (32 octets bruts, droits 0600). Ce chemin
# est sous console/data/, ignoré par git ; la clé est créée au premier usage.
CHEMIN_CLE_PRIVEE = Path(
    os.getenv(
        "CONSOLE_CLE_PRIVEE",
        str(DOSSIER_CONSOLE / "data" / "cles" / "console.key"),
    )
).expanduser()

# Clé de publication des paquets de mise à jour (SA-13). Distincte de la clé
# de session des opérateurs, fichier 0600, jamais dans git.
CHEMIN_CLE_PUBLICATION = Path(
    os.getenv(
        "CONSOLE_CLE_PUBLICATION",
        str(DOSSIER_CONSOLE / "data" / "cles" / "publication.key"),
    )
).expanduser()

# Dossier de stockage des paquets publiés (archives .tar.gz + manifestes).
DOSSIER_PAQUETS = Path(
    os.getenv(
        "CONSOLE_DOSSIER_PAQUETS",
        str(DOSSIER_CONSOLE / "data" / "paquets"),
    )
).expanduser()

# « dev » tolère le secret de développement ; « prod » exige CONSOLE_SECRET.
MODE = os.getenv("CONSOLE_MODE", "dev").lower()

# Secret de signature des jetons. Valeur de développement uniquement : en
# production, CONSOLE_SECRET doit être défini dans console/.env.
SECRET = os.getenv("CONSOLE_SECRET", "console-secret-de-developpement-a-changer")

DUREE_JETON_S = int(os.getenv("CONSOLE_DUREE_JETON", "43200"))  # 12 heures

# Limite anti force-brute de l'activation (SA-09) : 5 échecs par adresse dans
# une fenêtre de 15 minutes, comme la connexion de la caisse.
MAX_ECHECS_ACTIVATION = int(os.getenv("CONSOLE_MAX_ECHECS_ACTIVATION", "5"))
FENETRE_ECHECS_ACTIVATION_S = int(
    os.getenv("CONSOLE_FENETRE_ECHECS_ACTIVATION", "900")
)
COUT_BCRYPT = int(os.getenv("CONSOLE_COUT_BCRYPT", "12"))

# URL de base de l'API caisse pour les actions maintenance (tests : TestClient).
URL_OFFICINE_CALLBACK = os.getenv("CONSOLE_URL_OFFICINE", "").strip()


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
