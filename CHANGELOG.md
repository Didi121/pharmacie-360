# Journal des modifications (CHANGELOG) — Pharmacie 360

> Ce fichier raconte **ce qui a réellement été livré**, version par version.
> Règle : à la fin de chaque phase, déplacer le bloc correspondant de
> « À venir » vers « Historique », avec la date de livraison.
> Format inspiré de *Keep a Changelog*. Ordre : la version la plus récente en premier.

---

## À venir (non publié)

### 0.4.0 — Client terminal (Phase 3)
- **Ajouté** : application Textual (connexion, accueil, stock, caisse), cliquable à la souris
- **Ajouté** : client HTTP asynchrone (`api_client.py`)
- **Ajouté** : vérifications manuelles TUI-01 à TUI-08

### 0.5.0 — Client web (Phase 4)
- **Ajouté** : interface web tactile mobile-first (HTML/CSS/JS sans framework)
- **Ajouté** : écrans connexion, tableau de bord, stock, caisse
- **Ajouté** : vérifications manuelles WEB-01 à WEB-07

### 0.6.0 — Assistant IA (Phase 5)
- **Ajouté** : interface abstraite `Assistant` + liste blanche de contexte
- **Ajouté** : implémentation Ollama (locale), chat terminal et web
- **Ajouté** : vérifications IA-01 à IA-06

### 1.0.0 — Mise en service (Phase 6)
- **Ajouté** : accès distant sécurisé (Tailscale, HTTPS)
- **Ajouté** : sauvegardes automatiques (cron) et démarrage automatique (systemd)
- **Ajouté** : script de réinitialisation de mot de passe
- **Ajouté** : vérifications SYS-01 à SYS-06

---

## Historique

## [0.3.0] — 2026-11-03
### Ajouté
- Validation Pydantic de toutes les entrées (`api/schemas.py`)
- Authentification par jeton et contrôle des rôles sur toutes les routes (`api/dependances.py`)
- Routes : connexion/comptes, médicaments, alertes, réapprovisionnement, ventes, historique, statistiques
- 17 tests d'API (56 tests au total dans la suite) + `scripts/creer_compte.py` (premier compte)
- Scénario réel vérifié en curl : connexion → jeton → ajout (201) → vente → alerte, sans jeton → 401

## [0.2.0] — 2026-11-03
### Ajouté
- `core/config.py` (configuration par variables d'environnement, profil monnaie)
- `core/base_donnees.py` + `core/schema.sql` (SQLite, WAL, clés étrangères, transactions)
- `core/securite.py` (bcrypt, jetons JWT, rôles, journal d'audit)
- `core/stock.py` (CRUD, recherche, alertes, réapprovisionnement)
- `core/ventes.py` (ventes transactionnelles, historique, statistiques)
- 32 tests automatiques (SEC, STO, VEN) + `scripts/demo.py`
- `serveur/main.py` : initialisation automatique de la base au démarrage

## [0.1.0] — 2026-11-03
### Ajouté
- Structure des dossiers (`serveur/`, `client_terminal/`, `tests/`, `scripts/`)
- Environnement virtuel et `requirements.txt`
- `.gitignore`, `.env.example`, `README.md`, configuration pytest
- `serveur/main.py` minimal : route `GET /api/sante` (état du serveur + profil monnaie FCFA) et page d'accueil provisoire
- Dépôt git initialisé

<!-- Modèle pour une version livrée :
## [0.1.0] — 2026-XX-XX
### Ajouté
- ...
### Modifié
- ...
### Corrigé
- ...
-->
