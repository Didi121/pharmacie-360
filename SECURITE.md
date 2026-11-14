# Sécurité — Pharmacie 360

> Les données de santé sont **sensibles**. Ce fichier dit où sont les secrets,
> les règles à respecter, et quoi faire si quelque chose arrive.
> À relire avant de toucher à la configuration, et en cas de doute.

---

## 1. Où sont les secrets

| Secret | Où il vit | Règles |
|---|---|---|
| Clé de signature des jetons (`PHARMACIE_SECRET`) | `.env` à la racine | jamais dans git, jamais dans le code, jamais envoyée par message |
| Secret de la console (`CONSOLE_SECRET`) | `console/.env` | **distinct** de `PHARMACIE_SECRET` ; jamais dans git ; 32 caractères minimum en production |
| Mots de passe utilisateurs | base de données, **hachés** (bcrypt) | jamais en clair ; 8 caractères minimum ; un compte par personne |
| Clé de licence (`P360-…`) | **jamais en clair** : empreinte SHA-256 + 4 derniers caractères en base | ne pas la recopier dans un message, un journal ou une capture ; la console la montrera une seule fois |
| Clé privée Ed25519 de l'officine | `serveur/data/cles/officine.key` (32 octets, `0600`, dossier `0700`) | jamais dans git, jamais copiée dans un message ; la sauvegarder avec la base ; seule la clé publique part à l'activation |
| Clé publique de la console | `officine.cle_publique_console` en base | épinglée à l'activation ; une réponse qui ne correspond pas à cette clé est refusée (messages suivants) |
| Clés Tailscale | gérées par Tailscale | ne jamais partager un appareil, ne jamais donner ses identifiants |

`.env` est exclu de git par `.gitignore` — **vérifier avant chaque commit**
qu'aucun secret n'apparaît dans les fichiers versionnés : `git status` ne doit
jamais montrer `.env`.

`PHARMACIE_CONSOLE_URL` n'est **pas** un secret : c'est l'adresse de la console
Super admin. Vide par défaut, elle signifie « aucun envoi réseau » ; les
remontées restent alors dans la file locale `file_remontee` et l'activation
répond « Console non configurée. » sans aucune connexion.
Une console distante doit utiliser **HTTPS** : l'activation transmet la clé
de licence en clair une seule fois. HTTP n'est autorisé que sur loopback.

---

## 2. Règles permanentes

1. **Jamais** ouvrir le port 8000 sur Internet (routeur). L'accès distant passe
   **uniquement** par Tailscale (chiffré de bout en bout, HTTPS).
2. **Jamais** stocker un mot de passe ou une clé dans le code ou dans git.
3. **Jamais** partager un compte : le journal d'audit doit savoir *qui* a fait quoi.
4. **Jamais** brancher le serveur sur un Wi-Fi public non maîtrisé sans Tailscale.
5. **Toujours** vérifier les mises à jour (voir `GUIDE-MAINTENANCE.md` §5) : elles
   corrigent des failles de sécurité.
6. **Toujours** consigner les actions sensibles : le journal d'audit de l'application
   est fait pour être relu.
7. **L'assistant IA** ne reçoit que ce que la liste blanche autorise : jamais de prix
   d'achat, jamais de données personnelles, jamais la base entière.
8. **Les sessions sont révocables côté serveur** (table `sessions`, chantier C) :
   chaque jeton porte un `jti` et sa ligne en base. Déconnexion, changement ou
   réinitialisation de mot de passe, désactivation d'un compte → le jeton est
   révoqué, même s'il a été copié. L'inactivité (15 min par défaut, réglable par
   `PHARMACIE_INACTIVITE` dans `.env`) est jugée par le serveur : un jeton resté
   sans requête est refusé. Côté web, le jeton vit en `sessionStorage` (il disparaît
   à la fermeture de l'onglet) ; le terminal le garde en mémoire.

---

## 3. Conduite à tenir en cas d'incident

| Incident | Actions, dans l'ordre |
|---|---|
| **Mot de passe compromis** | 1) Réinitialiser le mot de passe de la personne (`reinitialiser_mot_de_passe`) · 2) relire le journal d'audit pour vérifier qu'il n'y a pas d'action suspecte · 3) consigner dans `JOURNAL-PROJET.md` |
| **Suspicion d'accès non autorisé** | 1) Couper l'accès réseau (arrêter Tailscale : `tailscale down`) · 2) relire le journal d'audit · 3) changer le secret `.env` (toutes les sessions seront déconnectées) · 4) prévenir les utilisateurs de changer leurs mots de passe |
| **Téléphone/tablette perdu ou volé** | 1) Retirer l'appareil dans la console d'administration Tailscale (il ne peut plus se connecter) · 2) changer les mots de passe de la personne |
| **Secret `.env` exposé** (envoyé, montré, publié) | 1) Générer un nouveau secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) · 2) le mettre dans `.env` · 3) redémarrer le serveur : tous les jetons deviennent invalides, chacun se reconnecte |
| **Panne ou corruption** | Restaurer la dernière sauvegarde (`GUIDE-MAINTENANCE.md` §4) |

**Principe général** : en cas de doute, couper d'abord l'accès, ensuite enquêter,
ensuite corriger, et **toujours** écrire dans le journal de bord.

---

## 4. Checklist mensuelle (5 minutes)

- [ ] `pytest` : tout est vert
- [ ] Une sauvegarde récente existe dans `sauvegardes/` (et une copie hors du PC)
- [ ] Le secret `.env` n'a jamais été partagé ni versionné (`git status` propre)
- [ ] Les appareils Tailscale connectés sont bien les nôtres (`tailscale status`)
- [ ] Les comptes existants correspondent aux personnes qui travaillent encore ici
- [ ] Les mises à jour de dépendances sont faites et testées

---

## 5. Rappel : pourquoi tant de précautions ?

Une pharmacie gère des **données de santé** : elles appartiennent aux patients et à
l'établissement, pas au logiciel. Une fuite peut avoir des conséquences légales,
financières et humaines. La sécurité n'est pas une option du plan : c'est une phase
et un réflexe (phase 6, tests SYS-05/SYS-06).
