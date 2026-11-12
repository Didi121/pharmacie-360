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
| Créer un compte | `python -m scripts.creer_compte <nom> <mot_de_passe> <pharmacien\|vendeur\|caissier\|assistant>` |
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

**Installer le service (une seule fois — T6.3, à faire ensemble)** :
```bash
cd pharmacie
sudo cp scripts/pharmacie.service /etc/systemd/system/pharmacie.service
sudo systemctl daemon-reload
sudo systemctl enable --now pharmacie
```
- ⚠ Adapter `User` et `WorkingDirectory` dans `scripts/pharmacie.service` si le projet
  n'est pas dans `/home/abdyhw/Bureau/py/pharmacie`.
- L'unité a déjà été **validée par `systemd-analyze verify`** ✓ : il ne reste que ces
  commandes (mot de passe sudo requis), puis le test après redémarrage (SYS-02).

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
Chaque exécution laisse aussi une **trace locale** dans la table
`evenements_sauvegarde` et dans le journal d'audit : succès ou échec, taille et
empreinte SHA-256. Si l'écriture de cette trace échoue, la copie est conservée
et le script sort en succès dès que la copie existe.

La santé et les sauvegardes s'empilent dans la table `file_remontee` pour un
envoi ultérieur. Tant que `PHARMACIE_CONSOLE_URL` est vide (défaut), aucun
appel réseau n'est tenté : les lignes restent sur place.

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
| Créer un caissier | `python -m scripts.creer_compte <nom> <mot_de_passe> caissier` |
| Créer un assistant | `python -m scripts.creer_compte <nom> <mot_de_passe> assistant` |
| Mot de passe perdu | `python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mot_de_passe>` (phase 6) |
| Supprimer un compte | ⚠ pas de suppression directe : un compte lié à des ventes doit rester pour l'historique. Si nécessaire, en discuter avec le modèle et consigner dans le journal. |

**Comptes réels (T6.5, à faire ensemble)** : décider le **nom et le rôle de chaque
personne** de la pharmacie, puis créer chaque compte avec la commande ci-dessus
(un compte par personne, jamais partagé). Les comptes de démo existants
(`dr.demo`, `caissier.demo`) ont déjà des mots de passe forts.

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

---

## 9. Accès distant avec Tailscale (T6.1, test SYS-01)

> But : ouvrir la pharmacie depuis le téléphone **en 4G**, avec le **cadenas HTTPS
> vert**. Le port 8000 n'est JAMAIS ouvert sur Internet : Tailscale chiffre tout
> de bout en bout (voir `SECURITE.md`).

**À faire ensemble (nécessite ton compte Tailscale + mot de passe sudo)** :

1. **Sur le PC** : installer Tailscale (<https://tailscale.com/download>), puis
   ```bash
   sudo tailscale up
   ```
   et se connecter avec **ton** compte (celui de la pharmacie).
2. **Sur le téléphone** : installer l'application Tailscale (App Store / Play Store)
   et se connecter avec le **même** compte.
3. **Sur le PC** :
   ```bash
   tailscale serve --bg 8000
   ```
   → l'URL HTTPS de la machine s'affiche (forme `https://<machine>.ts.net`).
4. **Sur le téléphone** : couper le Wi-Fi, passer en 4G, ouvrir cette URL :
   la page de connexion s'affiche avec le cadenas vert → **SYS-01 est vérifié**.

**Vérifications et entretien** :

| Fréquence | Quoi vérifier | Comment |
|---|---|---|
| De temps en temps | Les appareils du réseau | `tailscale status` : seuls nos appareils doivent apparaître |
| Téléphone perdu/volé | Le retirer du réseau | console d'administration Tailscale → retirer l'appareil |
| Soupçon d'intrusion | Couper l'accès | `tailscale down` (puis suivre `SECURITE.md` §3) |

---

## 10. Assistant IA avec Ollama (T5.2, test IA-02)

> But : poser une question dans l'écran 🤖 (web ou terminal) et obtenir une réponse
> d'un modèle **local**. Les données restent sur la machine : le modèle ne reçoit
> que la question + une liste blanche (code, nom, stock, seuil d'alerte) — jamais
> de prix ni de données personnelles (voir `SECURITE.md`).

**À faire ensemble (décision déjà reportée — quand tu voudras l'activer)** :

1. Installer Ollama : <https://ollama.com>
   (Linux : `curl -fsSL https://ollama.com/install.sh | sh`)
2. Télécharger un modèle :
   ```bash
   ollama pull llama3.2        # modèle par défaut conseillé
   ollama list                 # vérifier qu'il est là
   ```
3. Dans `.env` :
   ```bash
   PHARMACIE_IA_FOURNISSEUR=ollama
   # optionnel : PHARMACIE_IA_MODELE=llama3.2  ·  PHARMACIE_IA_URL=http://localhost:11434
   ```
4. Redémarrer le serveur, puis poser une question dans l'écran 🤖 → **IA-02 est vérifié**.

**Sans configuration**, l'assistant répond clairement « non configuré » et tout le
reste fonctionne. Changer de modèle plus tard (Ollama → cloud) ne demande de
modifier qu'**un seul fichier** : `serveur/services/assistant.py`.

---

## 11. Console Super admin (à partir de SA-06)

La console est un **programme séparé** : elle a sa propre base
(`console/data/console.db`), son propre secret (`CONSOLE_SECRET`) et le port
**8100**. Elle ne lit jamais `serveur/data/pharmacie.db`.

```bash
pip install -r console/requirements.txt
cp console/.env.example console/.env    # puis changer CONSOLE_SECRET
python -m console.scripts.creer_operateur sambo 'un-mot-de-passe-solide'
uvicorn console.main:app --host 127.0.0.1 --port 8100
```

- Vérifier la santé : `curl http://127.0.0.1:8100/api/sante` →
  `{"etat":"ok","service":"console"}`.
- Tests de la console : `cd console && pytest -q` (séparés de la suite racine).
- `CONSOLE_SECRET` doit faire **32 caractères minimum** ; en mode `prod`, il est
  obligatoire. C'est un secret **distinct** de `PHARMACIE_SECRET`.

### Activer une licence (SA-09)

1. Dans la console, créer l'officine et émettre sa licence
   (`console.scripts.creer_licence`). La clé `P360-…` s'affiche une seule fois.
2. Sur l'officine, renseigner l'identité puis enregistrer la licence
   (`PUT /api/officine` puis `POST /api/officine/licence`).
3. Renseigner `PHARMACIE_CONSOLE_URL` dans `.env` (adresse de la console, sans
   secret) et redémarrer le serveur.
4. Dans **Comptes → Mon officine**, saisir à nouveau la clé dans le formulaire
   d'activation puis cliquer sur **Activer la licence**. Le champ est vidé après
   la tentative et la clé n'est pas stockée en clair. Pour un appel manuel :

   ```bash
   curl -X POST http://127.0.0.1:8000/api/officine/activation \
     -H "Authorization: Bearer <jeton pharmacien>" \
     -H "Content-Type: application/json" \
     -d '{"cle":"P360-XXXX-XXXX-XXXX"}'
   ```

5. Vérifier `GET /api/officine/licence` : statut `active`, formule, date
   d'expiration et `verifiee_le` renseignés ; `GET /api/officine` montre la
   clé publique de la console dans `cle_publique_console`.

La clé privée de l'officine est créée automatiquement dans
`serveur/data/cles/officine.key` (32 octets, droits `0600`, dossier `0700`).
Elle est **ignorée par git** et doit être sauvegardée avec la base. Si ce
fichier est perdu, la console refuse une nouvelle clé (409) : contacter le
Super admin, ne jamais écraser la clé en silence.

Si `PHARMACIE_CONSOLE_URL` est vide, l'activation répond « Console non
configurée. » sans aucun appel réseau : la caisse continue de fonctionner et
les ventes restent possibles.

Pour une console distante, `PHARMACIE_CONSOLE_URL` doit commencer par
`https://`. `http://` est accepté uniquement pour `localhost` ou une adresse
loopback (`127.0.0.1`, `::1`), lorsque la console tourne sur la même machine.
