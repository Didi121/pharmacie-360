# Guide de maintenance — Pharmacie 360

> Le mode d'emploi pour faire tourner l'application **au quotidien, sans aide extérieure**.
> Tous les chemins sont donnés depuis la racine du projet (`pharmacie/`).
> Avant toute manipulation : activer l'environnement virtuel (`source .venv/bin/activate`).

---

## 1. Vue d'ensemble des commandes

| Action | Commande |
|---|---|
| Démarrer le serveur (développement) | `uvicorn serveur.main:app --reload --host 127.0.0.1 --port 8000` |
| Démarrer le serveur (production) | `sudo systemctl start pharmacie` (phase 6) |
| Arrêter le serveur (production) | `sudo systemctl stop pharmacie` |
| Voir les journaux du serveur | `journalctl -u pharmacie -f` (production) ou la console (développement) |
| Lancer tous les tests | `pytest` |
| Lancer l'interface terminal | `python -m client_terminal` (phase 3) |
| Créer un compte | `python -m scripts.creer_compte <nom> <mot_de_passe> <pharmacien\|vendeur>` |
| Réinitialiser un mot de passe | `python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mot_de_passe>` (phase 6) |
| Sauvegarde manuelle | `bash scripts/sauvegarde.sh` |
| Démonstration (base temporaire) | `python -m scripts.demo` |
| Commandes courtes | `make run`, `make test`, `make sauvegarde`… (voir `Makefile`) |

---

## 2. Démarrage et arrêt du serveur

**En développement** (pendant la construction du projet) :
```bash
cd pharmacie
source .venv/bin/activate
uvicorn serveur.main:app --reload --host 127.0.0.1 --port 8000
```
- `--reload` : le serveur redémarre seul à chaque modification de code.
- `--host 127.0.0.1` : le serveur n'écoute que le PC — c'est volontaire. Le téléphone s'y connecte **via Tailscale** (§9), jamais en exposant le port sur le réseau local ou Internet (SECURITE.md règle 1).
- Arrêt : `Ctrl+C`.

**En production** (phase 6, service systemd) :
```bash
sudo systemctl start pharmacie     # démarrer
sudo systemctl stop pharmacie      # arrêter
sudo systemctl status pharmacie    # vérifier l'état
journalctl -u pharmacie -f         # suivre les journaux en direct
```
Le service redémarre tout seul au démarrage du PC (testé par SYS-02).

---

## 3. Sauvegardes

**Ce qui est sauvegardé** : la base `serveur/data/pharmacie.db` (toutes les données).
Le fichier `.env` (secrets) est à conserver précieusement ailleurs aussi — une note papier
ou un gestionnaire de mots de passe.

**Sauvegarde manuelle** :
```bash
bash scripts/sauvegarde.sh
```
Crée une copie horodatée dans `serveur/data/sauvegardes/`.
(Le script utilise l'API de sauvegarde de SQLite : on peut le lancer **sans arrêter le serveur**.)

**Sauvegarde automatique** (phase 6) : une tâche cron l'exécute chaque jour à 2 h du matin :
```
0 2 * * * /chemin/vers/pharmacie/scripts/sauvegarde.sh
```
Vérifier chaque semaine qu'une sauvegarde datée du jour précédent existe (test SYS-03).

**Bonus recommandé** : copier de temps en temps `sauvegardes/` sur une clé USB ou un
autre ordinateur. Une sauvegarde sur le même disque ne protège pas contre la panne du disque.

---

## 4. Restauration d'une sauvegarde (à suivre pas à pas)

> ⚠ On restaure rarement : uniquement après un problème. Ne jamais restaurer "pour essayer"
> sur la base réelle sans avoir fait d'abord une sauvegarde fraîche.

1. **Arrêter le serveur** : `sudo systemctl stop pharmacie` (ou `Ctrl+C` en développement).
2. **Sauvegarde de sécurité de la base actuelle** (au cas où) :
   ```bash
   bash scripts/sauvegarde.sh
   ```
3. **Copier la sauvegarde choisie** sur la base :
   ```bash
   cp serveur/data/sauvegardes/pharmacie-2026-11-02.db serveur/data/pharmacie.db
   ```
4. **Supprimer les fichiers résiduels de SQLite** (WAL) pour repartir propre :
   ```bash
   rm -f serveur/data/pharmacie.db-wal serveur/data/pharmacie.db-shm
   ```
5. **Redémarrer le serveur** : `sudo systemctl start pharmacie`.
6. **Vérifier** : se connecter et contrôler que les données sont bien là (test SYS-04).
7. **Consigner** l'opération dans `JOURNAL-PROJET.md` (quoi, quand, pourquoi).

---

## 5. Mise à jour du projet

**Mettre à jour les dépendances** :
```bash
source .venv/bin/activate
pip install -r requirements.txt
```
Puis **toujours** relancer les tests : `pytest`.
Si une mise à jour casse quelque chose et que `pytest` échoue : recréer l'environnement
de zéro (voir `DEPANNAGE.md`, section « Tout reconstruire »).

**Mettre à jour le code** : uniquement via les phases du plan et les sessions guidées
(voir `agent.md`). Après chaque évolution : `pytest`, puis une sauvegarde, puis un commit git.

---

## 6. Gestion des comptes

| Besoin | Commande / action |
|---|---|
| Créer un pharmacien | `python -m scripts.creer_compte <nom> <mot_de_passe> pharmacien` |
| Créer un vendeur | `python -m scripts.creer_compte <nom> <mot_de_passe> vendeur` |
| Mot de passe perdu | `python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mot_de_passe>` (phase 6) |
| Supprimer un compte | ⚠ pas de suppression directe : un compte lié à des ventes doit rester pour l'historique. Si nécessaire, en discuter avec le modèle et consigner dans le journal. |

Règles : un compte **par personne**, jamais de compte partagé (le journal d'audit doit
savoir *qui* a fait quoi). Mots de passe d'au moins 8 caractères, uniques.

---

## 7. Vérifications courantes

| Fréquence | Quoi vérifier | Comment |
|---|---|---|
| Chaque jour | Le serveur répond | ouvrir `http://localhost:8000` (ou l'URL Tailscale) |
| Chaque jour | Le journal d'audit | les ventes de la journée y figurent |
| Chaque semaine | Les sauvegardes | une sauvegarde datée récente dans `sauvegardes/` |
| Chaque semaine | Les alertes de stock | écran stock → onglet alertes |
| Chaque mois | Les tests | `pytest` (tout doit rester vert) |
| Chaque mois | L'espace disque | `df -h` (le disque ne doit pas être plein) |
| Chaque mois | Les mises à jour | `pip install -r requirements.txt` + `pytest` |

---

## 8. Où trouver quoi

| Ressource | Emplacement |
|---|---|
| Base de données | `serveur/data/pharmacie.db` |
| Sauvegardes | `serveur/data/sauvegardes/` |
| Secrets | `.env` (jamais dans git !) |
| Journaux serveur | `journalctl -u pharmacie` (production) |
| Journal d'audit applicatif | table `journal` de la base |
| Tests | `tests/` |
| Historique des versions | `CHANGELOG.md` |
| Problèmes connus | `DEPANNAGE.md` |
