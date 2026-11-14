"""Point d'entrée de la console Super admin (SA-06).

Lancement (depuis la racine du projet) :
    uvicorn console.main:app --host 127.0.0.1 --port 8100

La console a sa propre base (`console/data/console.db`) et son propre secret
(`CONSOLE_SECRET`). Elle n'importe pas `serveur` et ne lit jamais
`serveur/data/pharmacie.db`.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import __version__, base_donnees, config
from .routes import activation, auth, maintenance, officines, paquets, remontees


@asynccontextmanager
async def duree_de_vie(_app: FastAPI):
    """Vérifie le secret puis prépare la base de la console."""
    config.verifier_secret()
    base_donnees.initialiser_base()
    yield


app = FastAPI(
    title="Console Super admin — Pharmacie 360",
    description="Console séparée de la caisse : opérateurs, officines et remontées.",
    version=__version__,
    lifespan=duree_de_vie,
)


@app.get("/api/sante")
def sante() -> dict:
    """État de la console — volontairement distinct de la santé de la caisse."""
    return {"etat": "ok", "service": "console"}


app.include_router(auth.routeur)
app.include_router(activation.routeur)
app.include_router(remontees.routeur)
app.include_router(officines.routeur)
app.include_router(paquets.routeur)
app.include_router(maintenance.routeur)
