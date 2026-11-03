# Pharmacie 360

Gestion de pharmacie **simple, légère, robuste et évolutive** — le successeur moderne
de Cryptoterm : PC (terminal cliquable), téléphone/tablette (web tactile), et bientôt
un assistant IA. Monnaie : **FCFA** par défaut (euro/dollar possibles).

## Documents de pilotage (à lire dans l'ordre)

- `plan-pharmacie.md` — l'architecture, les choix techniques, la sécurité, les 6 phases
- `suivi-progression.md` — les 45 tâches cochables (où on en est)
- `plan-tests.md` — les 76 tests qui prouvent que tout marche
- `agent.md` — les règles de conduite du modèle (à relire à chaque session)
- `GUIDE-MAINTENANCE.md` · `DEPANNAGE.md` · `SECURITE.md` · `GLOSSAIRE.md` — l'exploitation
- `tableau-de-bord.html` — suivi visuel interactif (à ouvrir dans un navigateur)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Démarrage rapide

```bash
cp .env.example .env        # puis modifier PHARMACIE_SECRET !
uvicorn serveur.main:app --reload --host 0.0.0.0 --port 8000
```

- PC : <http://localhost:8000>
- Téléphone/tablette (même Wi-Fi) : <http://ADRESSE-IP-DU-PC:8000> (trouver l'adresse avec `hostname -I`)
- État du serveur + profil monnaie : <http://localhost:8000/api/sante>

## Tests

```bash
pytest
```

## Commandes courtes

`make test`, `make run`, `make demo`, `make sauvegarde`… (voir le `Makefile`).

## État du projet

Phase 0 (socle) en cours — voir `suivi-progression.md` et `CHANGELOG.md`.
