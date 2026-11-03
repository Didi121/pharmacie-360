# Journal des modifications (CHANGELOG) — Pharmacie 360

> Ce fichier raconte **ce qui a réellement été livré**, version par version.
> Règle : à la fin de chaque phase, déplacer le bloc correspondant de
> « À venir » vers « Historique », avec la date de livraison.
> Format inspiré de *Keep a Changelog*. Ordre : la version la plus récente en premier.

---

## À venir (non publié)

### 0.1.0 — Socle du projet (Phase 0)
- **Ajouté** : structure des dossiers (`serveur/`, `client-terminal/`, `tests/`, `scripts/`)
- **Ajouté** : environnement virtuel et `requirements.txt`
- **Ajouté** : `.gitignore`, `.env.example`, `README.md`, configuration pytest
- **Ajouté** : `serveur/main.py` minimal avec route `GET /api/sante` (état du serveur + profil monnaie)
- **Ajouté** : dépôt git initialisé

### 0.2.0 — Cœur métier (Phase 1)
- **Ajouté** : `core/config.py` (configuration par variables d'environnement)
- **Ajouté** : `core/base_donnees.py` + `core/schema.sql` (SQLite, WAL, transactions)
- **Ajouté** : `core/securite.py` (bcrypt, jetons JWT, rôles, journal d'audit)
- **Ajouté** : `core/stock.py` (CRUD, recherche, alertes, réapprovisionnement)
- **Ajouté** : `core/ventes.py` (ventes transactionnelles, historique, statistiques)
- **Ajouté** : 32 tests automatiques (SEC, STO, VEN) + `scripts/demo.py`

### 0.3.0 — API (Phase 2)
- **Ajouté** : validation Pydantic des entrées (`api/schemas.py`)
- **Ajouté** : authentification et rôles sur toutes les routes (`api/dependances.py`)
- **Ajouté** : routes connexion/comptes, médicaments, alertes, ventes, statistiques
- **Ajouté** : 17 tests d'API + `scripts/creer_compte.py` (premier compte)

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

_(Aucune version publiée pour l'instant — la première livraison sera 0.1.0, fin de Phase 0.)_

<!-- Modèle pour une version livrée :
## [0.1.0] — 2026-XX-XX
### Ajouté
- ...
### Modifié
- ...
### Corrigé
- ...
-->
