# Glossaire — Pharmacie 360

> Les termes du projet expliqués simplement, pour relire à froid.
> Chaque définition tient en une ou deux phrases.

---

## Général

- **Application / app** : un programme informatique qui rend un service (ici : gérer la pharmacie).
- **Programme / script** : un fichier de code que l'ordinateur exécute.
- **Module** : un fichier Python que l'on peut réutiliser (`stock.py`, `ventes.py`…).
- **Paquet / package** : un dossier de modules Python (ex. `serveur/core/`).
- **Dépendance** : un logiciel externe dont notre projet a besoin (FastAPI, Textual…). On les installe avec `pip`, la liste est dans `requirements.txt`.
- **Bibliothèque standard (stdlib)** : les outils fournis avec Python, sans rien installer (`sqlite3`, `argparse`…). Toujours à privilégier.

## Environnement

- **Terminal** : la fenêtre où l'on tape des commandes.
- **Commande** : un texte tapé dans le terminal qui déclenche une action (`pytest`, `uvicorn…`).
- **Environnement virtuel (venv)** : un dossier `.venv/` qui isole les dépendances du projet du reste de l'ordinateur. On l'active avec `source .venv/bin/activate`.
- **Variable d'environnement** : une valeur de configuration stockée par l'ordinateur (ex. `PHARMACIE_SECRET`), lue par le code.
- **`.env`** : un fichier qui regroupe les variables d'environnement secrètes du projet. Jamais versionné dans git.
- **Git** : l'outil qui garde l'historique des fichiers. Un **commit** est une photo datée du projet ; on peut toujours revenir en arrière.
- **`pytest`** : l'outil qui exécute nos tests automatiques. Un test **vert** passe, un test **rouge** échoue.
- **Fixture** : en test, un décor préparé à l'avance (ex. une base temporaire) pour chaque test.

## Architecture

- **Client-serveur** : organisation en deux rôles : le **serveur** (qui détient les données) et les **clients** (terminal, web) qui s'y connectent. Un seul serveur, plusieurs clients.
- **Couche (layering)** : découpage du code en étages : `core/` (logique) → `api/` (porte d'entrée) → interfaces. Chaque étage ne connaît que celui du dessous.
- **Logique métier** : les règles du domaine (une vente décrémente le stock). Elle vit dans `core/` et ne dépend de rien d'autre.
- **Interface (UI)** : ce que l'on voit et manipule (écran terminal, page web).
- **API** : la porte d'entrée du serveur. Les clients lui envoient des demandes en **JSON** et reçoivent des réponses. La nôtre est sous `/api/`.
- **Route** : une adresse précise de l'API (ex. `POST /api/ventes`) avec une action associée.
- **JSON** : un format de texte universel pour échanger des données (`{"nom": "Paracétamol"}`).

## Interfaces

- **CLI** : interface en ligne de commande — on tape du texte, le programme répond. L'esprit de Cryptoterm.
- **TUI** : interface terminal "riche" : tableaux, boutons, couleurs, souris. La nôtre utilise **Textual**.
- **Web responsive** : une page web qui s'adapte à la taille de l'écran (téléphone, tablette, PC).
- **HTTP / HTTPS** : le langage du web. Le **S** signifie chiffré : personne ne peut lire en route.
- **Serveur web** : le programme qui répond aux navigateurs. Le nôtre s'appelle **uvicorn** (il fait tourner FastAPI).

## Base de données

- **Base de données** : un endroit organisé pour stocker les données durablement.
- **SQLite** : une base de données qui tient dans **un seul fichier**, sans installation. Parfaite pour notre échelle.
- **Table** : une grille de données (utilisateurs, médicaments, ventes…). Chaque **ligne** = un enregistrement, chaque **colonne** = une propriété.
- **Transaction** : un ensemble d'écritures qui réussit **entièrement ou pas du tout** (une vente ne peut pas décrémenter le stock à moitié).
- **WAL** : un mode de SQLite qui permet de lire pendant qu'on écrit, sans blocage.
- **Unité mineure** : la plus petite unité de la monnaie utilisée. Tous les montants sont stockés en **entiers d'unités mineures**, pour ne jamais avoir d'erreur d'arrondi. FCFA : 1 unité mineure = 1 FCFA (`2500` = 2 500 FCFA). Euro/dollar : 1 unité mineure = 1 centime (`2500` = 25,00 €).
- **XOF / FCFA** : le code ISO (XOF) et le symbole (FCFA) du franc CFA, monnaie par défaut du projet. L'euro ou le dollar s'activent plus tard en changeant 3 valeurs de configuration, sans toucher au code.

## Sécurité

- **Hachage** : transformer un mot de passe en empreinte illisible à sens unique (impossible de retrouver l'original). On ne stocke que l'empreinte.
- **bcrypt** : l'outil de hachage utilisé : lent volontairement, pour décourager la force brute.
- **Jeton (JWT)** : un "badge d'accès" signé, délivré à la connexion, valable 12 h. Sans badge valide : 401.
- **Rôle** : le niveau de droits d'un compte : **pharmacien** (tout), **assistant** (peut dispenser les stupéfiants (si la permission lui est accordée)), **vendeur** (ventes + lecture), **caissier** (encaissement uniquement).
- **Journal d'audit** : la table `journal` qui enregistre qui a fait quoi, quand. La mémoire de sécurité de l'application.
- **Tailscale** : un réseau privé virtuel : les appareils s'y connectent comme s'ils étaient côte à côte, chiffré, sans ouvrir de port sur Internet.

## Intelligence artificielle

- **Modèle de langage (LLM)** : un programme capable de répondre en langage naturel (Ollama, ChatGPT, Claude…).
- **Ollama** : un outil pour faire tourner un modèle **sur notre propre machine** : gratuit, et les données ne sortent pas de la pharmacie.
- **Interface abstraite** : un contrat (`Assistant`) qui permet de changer de modèle sans toucher au reste du code.
- **Liste blanche** : la liste de ce que l'on a le droit d'envoyer au modèle — rien d'autre.
