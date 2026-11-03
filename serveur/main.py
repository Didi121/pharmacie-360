"""Point d'entrée du serveur Pharmacie 360.

Phase 0 — version minimale :
  - route de santé GET /api/sante (état du serveur + profil monnaie)
  - page d'accueil web provisoire servie à la racine (/)

Lancement (depuis la racine du projet, avec le venv activé) :
    uvicorn serveur.main:app --reload --host 0.0.0.0 --port 8000

La suite (phases 1 et 2) ajoutera : la logique métier (core/), les routes
de l'API (api/), et l'initialisation de la base au démarrage.
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

# TODO Phase 1 : ces trois valeurs seront centralisées dans serveur/core/config.py
# (lecture du fichier .env via python-dotenv). Valeurs par défaut : FCFA (XOF).
CODE_MONNAIE = os.getenv("PHARMACIE_MONNAIE", "XOF")
SYMBOLE_MONNAIE = os.getenv("PHARMACIE_SYMBOLE_MONNAIE", "FCFA")
DIVISIONS_MONNAIE = int(os.getenv("PHARMACIE_DIVISIONS", "1"))

app = FastAPI(
    title="Pharmacie 360",
    description="Gestion de pharmacie : terminal, web et (bientôt) assistant IA.",
    version="0.1.0",
)


@app.get("/api/sante")
def sante() -> dict:
    """État du serveur + profil monnaie que tous les clients utilisent pour afficher les prix."""
    return {
        "etat": "ok",
        "monnaie": {
            "code": CODE_MONNAIE,
            "symbole": SYMBOLE_MONNAIE,
            "divisions": DIVISIONS_MONNAIE,
        },
    }


# Le client web (téléphone/tablette) sera servi ici — page provisoire en phase 0.
# ⚠ Ce montage doit rester APRÈS les routes de l'API, sinon il les masquerait.
DOSSIER_WEB = Path(__file__).resolve().parent / "web"
app.mount("/", StaticFiles(directory=str(DOSSIER_WEB), html=True), name="web")
