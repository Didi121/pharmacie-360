"""Point d'entrée du serveur Pharmacie 360.

Lancement (depuis la racine du projet, avec le venv activé) :
    uvicorn serveur.main:app --reload --host 127.0.0.1 --port 8000

- GET /api/sante : état du serveur + profil monnaie (utilisé par tous les clients).
- / (racine) : le client web (téléphone/tablette) — page provisoire en phase 0.
- La base SQLite est initialisée automatiquement au démarrage.
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api.routes import analyses as routes_analyses
from .api.routes import assistant as routes_assistant
from .api.routes import auth, commandes as routes_commandes, journal, partenaires
from .api.routes import formes as routes_formes
from .api.routes import maj as routes_maj
from .api.routes import consentements as routes_consentements
from .api.routes import maintenance as routes_maintenance
from .api.routes import officine as routes_officine
from .api.routes import registre as routes_registre
from .api.routes import stock, ventes
from .core import base_donnees, config, formes, grossistes, sante as sante_core


@asynccontextmanager
async def duree_de_vie(_app: FastAPI):
    """Prépare la base de données au démarrage du serveur.

    Refuse de démarrer sans un secret conforme (inspiré d'officine-erp) :
    en production, PHARMACIE_SECRET doit être défini dans .env et faire au
    moins 32 caractères ; en développement, le secret par défaut est toléré.
    """
    if config.MODE == "prod" and not os.environ.get("PHARMACIE_SECRET"):
        raise RuntimeError(
            "PHARMACIE_MODE=prod exige PHARMACIE_SECRET dans .env (32 caractères minimum)."
        )
    if len(config.SECRET) < 32:
        raise RuntimeError("PHARMACIE_SECRET trop court (32 caractères minimum).")
    base_donnees.initialiser_base()
    # Les grossistes répartiteurs du Bénin (ABMed) sont insérés s'ils manquent :
    # jamais de doublon, jamais d'écrasement d'une fiche existante.
    grossistes.initialiser_grossistes()
    # Formes déjà écrites sur les médicaments → catalogue de suggestions.
    conn = base_donnees.connexion()
    try:
        formes.assurer_catalogue(conn)
        conn.commit()
    finally:
        conn.close()
    yield


app = FastAPI(
    title="Pharmacie 360",
    description="Gestion de pharmacie : terminal, web et (bientôt) assistant IA.",
    version=sante_core.version_application(),
    lifespan=duree_de_vie,
)


@app.get("/api/sante")
def sante() -> dict:
    """État du serveur + profils monnaie et fiscalité que tous les clients
    utilisent pour afficher les prix et les taux (l'AIB exact est toujours
    calculé côté serveur)."""
    return {
        "etat": "ok",
        "monnaie": config.profil_monnaie(),
        "fiscalite": config.profil_fiscalite(),
    }


@app.get("/health")
def health() -> dict:
    """Alias de /api/sante pour les outils de surveillance qui sondent /health."""
    return {"etat": "ok", "monnaie": config.profil_monnaie()}


# Les routes de l'API (auth, stock, ventes, partenaires, journal, analyses, assistant) sous /api.
app.include_router(auth.routeur)
app.include_router(stock.routeur)
app.include_router(ventes.routeur)
app.include_router(partenaires.routeur)
app.include_router(routes_commandes.routeur)
app.include_router(routes_formes.routeur)
app.include_router(routes_officine.routeur)
app.include_router(routes_maj.routeur)
app.include_router(routes_maintenance.routeur)
app.include_router(routes_consentements.routeur)
app.include_router(journal.routeur)
app.include_router(routes_registre.routeur)
app.include_router(routes_analyses.routeur)
app.include_router(routes_assistant.routeur)


# Le client web (téléphone/tablette) est servi à la racine.
# ⚠ Ce montage doit rester APRÈS les routes de l'API, sinon il les masquerait.
DOSSIER_WEB = Path(__file__).resolve().parent / "web"
app.mount("/", StaticFiles(directory=str(DOSSIER_WEB), html=True), name="web")
