# Pharmacie 360

Gestion de pharmacie **simple, légère, robuste et évolutive** — le successeur moderne
de Cryptoterm : PC (terminal cliquable), téléphone/tablette (web tactile), et un
assistant IA. Monnaie : **FCFA** par défaut (euro/dollar possibles).

**État (2026-11-11)** : phases 0–4 validées · suite **360** tests verts · schéma versionné (`PRAGMA user_version`) · chantiers A→R livrés, commande groupée par grossiste (mise en service hors code).

## Documents de pilotage (à lire dans l'ordre)

- `plan-pharmacie.md` — l'architecture, les choix techniques, la sécurité, les 6 phases
- `suivi-progression.md` — les tâches cochables (phases + évolutions E)
- `plan-tests.md` — le plan de tests d'origine ; la suite réelle dépasse 350 tests
- `agent.md` — les règles de conduite du modèle (à relire à chaque session)
- `GUIDE-MAINTENANCE.md` · `DEPANNAGE.md` · `SECURITE.md` · `GLOSSAIRE.md` — l'exploitation
- `tableau-de-bord.html` — suivi visuel interactif (à ouvrir dans un navigateur)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # puis générer un vrai PHARMACIE_SECRET (voir SECURITE.md)
```

## Démarrage

### 1. Le serveur (obligatoire — c'est le cerveau)

```bash
uvicorn serveur.main:app --reload --host 127.0.0.1 --port 8000
```

- PC : <http://localhost:8000>
- Téléphone/tablette : via Tailscale (voir `GUIDE-MAINTENANCE.md` §9) — jamais en exposant le port sur le réseau local ou Internet (SECURITE.md règle 1)
- État du serveur + profil monnaie : <http://localhost:8000/api/sante>

### 2. Le premier compte (une seule fois)

```bash
python -m scripts.creer_compte <nom> <mot_de_passe> pharmacien
```

### 3. L'interface terminal (le PC de la pharmacie)

```bash
python -m client_terminal
```

Le terminal s'ouvre sur un thème sombre. `PHARMA_ICONES` choisit les glyphes :
`auto` (défaut, Nerd Font si la police du terminal l'annonce, sinon Unicode
étroit), `nerd`, `unicode` ou `aucune`. Ctrl+P ouvre la palette des modules
autorisés pour le compte.

### 4. L'interface web (téléphone / tablette)

Ouvrir <http://ADRESSE-IP-DU-PC:8000> dans le navigateur — rien à installer.

## Assistant IA (optionnel)

Sans configuration, l'assistant répond qu'il n'est pas activé (tout le reste marche).
Pour un modèle **local** (gratuit, données privées) :

1. Installer Ollama : <https://ollama.com>
2. `ollama pull llama3.2`
3. Dans `.env` : `PHARMACIE_IA_FOURNISSEUR=ollama` puis redémarrer le serveur.

## Les quatre profils

| Profil | Peut faire | Menu |
|---|---|---|
| **pharmacien** 👑 | tout : produits, entrées, inventaire, fournisseurs, commandes, ventes, factures, comptes, journal, chiffres | complet |
| **assistant** | ventes + lecture, **peut dispenser les produits contrôlés** | réduit |
| **vendeur** | ventes + lecture du stock, alertes, assistant (pas de produits contrôlés) | réduit |
| **caissier** | encaissement uniquement (depuis n'importe quel poste) | minimal (stock + caisse) |

Le **pharmacien est l'administrateur**. Dans **👥 Comptes**, il peut **cocher les modules
accordés à chaque utilisateur** (12 modules = menus) et **les opérations autorisées**
(16 permissions = écritures : ajouter/modifier/supprimer, entrée en stock, inventaire,
annulation, comptes, fournisseurs, commandes, produits contrôlés…). Chaque compte a ainsi
son propre niveau d'accès : menus ET opérations. Liste vide = préréglage du rôle.

## Modules

- **📝 Produits** : ajouter, modifier, supprimer (avec fournisseur, lot, péremption) — pharmacien
- **📥 Entrées en stock** : réception de marchandise — pharmacien
- **📋 Inventaire** : compter le stock réel, écarts journalisés — pharmacien
- **🚚 Fournisseurs** : fiches et rattachement — pharmacien
- **📦 Commandes** : préparation (brouillon → envoyée → reçue). Le stock n'entre
  qu'à la **réception** (quantités, lot, péremption), pas au seul passage au statut
  « reçue ». **Suggestion automatique de fin de journée** (cron 22:30, aussi disponible
  à tout moment) ; **tout commander chez un même grossiste en un choix**, avec
  exceptions ligne à ligne pour les ruptures — pharmacien
- **🧾 Ventes** : historique, **facture interne** (`F-AAAA-NNNNNNNNN`, compteur local,
  pas une facture MECeF), annulation (retour), export CSV — pharmacien
- **👥 Comptes** : création, réinitialisation, **modules par compte**, mon mot de passe,
  **identité de l'officine** (nom, ville, pays, identifiant public stable),
  **licence locale** (empreinte de la clé, statut « en attente » sans bloquer la caisse)
  et **activation auprès de la console** (seconde saisie de la clé, clé publique
  Ed25519 épinglée, URL vide = « Console non configurée. »)
- **🩺 Santé technique** : `GET /api/officine/sante` (version, schéma, taille de
  la base, espace disque libre) — pharmacien ; la route publique `/api/sante`
  ne change pas
- **🕵️ Journal** : audit complet (qui a fait quoi, quand) — pharmacien
- **🛒 Caisse** : panier + encaissement **espèces / MoMo / carte** (+ référence de transaction) — selon les modules
- **🤖 Assistant IA** : optionnel (Ollama local)
- Thème : monospace noir sur blanc, inspiré d'aion.bio

## Sécurité

- Connexion protégée contre la force brute (5 échecs / 15 min → blocage)
- Session révoquée si le compte est supprimé **ou désactivé** · déconnexion auto après 15 min
- **Produits contrôlés** (stupéfiants/psychotropes) : vente réservée aux comptes habilités
  (permission `gerer_produits_controles`, jamais accordée au caissier)
- **Audit infalsifiable** : le journal ne peut être ni modifié ni effacé (triggers SQLite)
- Mots de passe bcrypt, jamais en clair · en production, le serveur refuse de démarrer
  sans secret ≥ 32 caractères
- `SECURITE.md` pour la conduite en cas d'incident

## Tests et démonstrations

```bash
pytest                        # suite complète de la caisse (420 tests)
python -m scripts.demo        # démo du cœur métier (base temporaire)
python -m scripts.verifier_tui <nom> <mot_de_passe>   # pilotage auto de l'interface terminal (serveur lancé)
```

## Sauvegardes et sécurité

```bash
bash scripts/sauvegarde.sh    # sauvegarde manuelle (rotation : 30 dernières, trace locale)
python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mdp>
```

Chaque sauvegarde laisse une ligne dans `evenements_sauvegarde` (succès ou
échec, taille, empreinte SHA-256) et dans le journal d'audit. Si cette trace
échoue, la copie est conservée.

La santé et les sauvegardes s'empilent aussi dans la file locale
`file_remontee`, rejouable plus tard. Tant que `PHARMACIE_CONSOLE_URL` est vide
(défaut), aucun appel réseau n'est tenté et les lignes restent en place.

Détails : `GUIDE-MAINTENANCE.md` (exploitation), `DEPANNAGE.md` (problèmes courants),
`SECURITE.md` (incidents et règles).

## Console Super admin

La console est un **programme séparé** dans `console/` : sa propre base
`console/data/console.db`, son propre secret `CONSOLE_SECRET` et le port
**8100**. Elle n'importe pas `serveur` et ne lit jamais la base de la pharmacie.

```bash
pip install -r console/requirements.txt
cp console/.env.example console/.env    # puis changer CONSOLE_SECRET
python -m console.scripts.creer_operateur sambo 'un-mot-de-passe-solide'
uvicorn console.main:app --host 127.0.0.1 --port 8100
cd console && pytest -q                 # tests de la console
```

Détails : `console/README.md`.

## Commandes courtes

`make test`, `make run`, `make demo`, `make terminal`, `make sauvegarde`… (voir le `Makefile`).

## État du projet

- Phases **0 à 4 validées** ✅ · **Phase 5 en cours** (assistant : Ollama reporté par décision) ·
  **Phase 6 en cours** (actions sur les appareils : Tailscale, systemd, comptes réels,
  téléphone) — voir `suivi-progression.md`. Le plan d'origine comptait 45 tâches et 76 tests ;
  la suite réelle dépasse ce plan (en-tête de ce fichier).
