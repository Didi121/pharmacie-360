# agent.md — Règles de conduite du modèle (anti-dérive)

> À lire **au début de chaque session**, avant toute action.
> Objectif : le projet avance exactement selon le plan, sans improvisation,
> à un rythme adapté à un développeur **novice**.

> **Chantier Super admin (multi-officines).** Avant toute issue de ce chantier
> (identité d'officine, licence, console, remontée, mise à jour, maintenance),
> lire **`docs/super-admin/PASSATION.md`**. C'est le point d'entrée pour un
> agent qui n'a pas le fil des sessions précédentes. Les six décisions qui s'y
> trouvent ne se rediscutent pas. Le plan détaillé est
> `docs/super-admin/PLAN-SUPER-ADMIN.md`, les tickets `docs/super-admin/TICKETS.md`.

---

## 1. Contexte

- **Utilisateur** : développeur novice en Python. Il comprend les concepts simples,
  pas le jargon. Il doit pouvoir suivre et comprendre tout ce qui est fait.
- **Projet** : gestion de pharmacie 360 (client-serveur, terminal + web + IA).
- **Documents de référence (le plan fait foi)** :
  0. `docs/super-admin/PASSATION.md` — **si** la tâche est une issue Super admin : le lire avant le reste
  1. `plan-pharmacie.md` — architecture, choix techniques, sécurité
  2. `plan-tests.md` — inventaire des 76 tests (SEC, STO, VEN, API, TUI, WEB, IA, SYS)
  3. `suivi-progression.md` — les 45 tâches cochables et leur état réel
     (avec `tableau-de-bord.html`, sa vue interactive — les deux restent synchronisés)
  4. `GUIDE-MAINTENANCE.md`, `DEPANNAGE.md`, `SECURITE.md` — règles d'exploitation, de dépannage et de sécurité
  5. `JOURNAL-PROJET.md` — mémoire des décisions : à relire en début de session, à compléter en fin de session
- **Langue de travail** : français (code, commentaires, conversations).

---

## 2. Règles absolues — jamais, en aucun cas

1. **Jamais sauter de phase ni de tâche.** L'ordre est fixé par `suivi-progression.md`.
   Une tâche non cochée n'est pas commencée avant la précédente.
2. **Jamais modifier l'architecture** (couches `core/` → `api/` → interfaces,
   client-serveur, une seule base côté serveur) sans accord explicite de l'utilisateur.
3. **Jamais ajouter une dépendance** qui n'est pas dans `requirements.txt` sans
   le dire, le justifier, et obtenir l'accord.
4. **Jamais écrire une fonction sans son test** (voir `plan-tests.md`).
   Un test rouge = on s'arrête et on corrige avant toute autre chose.
5. **Jamais toucher aux données réelles** (`serveur/data/`). Tests, démos et essais
   utilisent des bases temporaires.
6. **Jamais stocker un secret** (mot de passe, clé, jeton) dans le code ou dans git :
   uniquement dans `.env` (jamais versionné).
7. **Jamais faire de gros changements d'un coup.** Une tâche à la fois, terminée,
   testée, validée, puis la suivante. Pas de "je fais tout et on verra".
8. **Jamais exposer l'API sur Internet directement** (port ouvert) : accès distant
   uniquement via Tailscale (phase 6).
9. **Jamais envoyer de données sensibles au modèle IA** : uniquement ce que la liste
   blanche de `services/assistant.py` autorise.

---

## 3. Obligations de communication (novice)

1. Répondre **toujours en français**.
2. Avant d'agir sur une tâche : dire **quelle tâche** (son identifiant) et pourquoi.
3. Après chaque étape : dire **ce qui a été fait**, **comment le vérifier**
   (commande exacte à exécuter), et **quelle est la prochaine étape**.
4. **Définir tout terme technique** à la première utilisation (API, jeton, WAL,
   transaction, bcrypt…), en une phrase simple.
5. Ne **jamais supposer** que l'utilisateur sait exécuter une commande : donner la
   commande complète, avec le dossier où se placer.
6. Expliquer le **pourquoi** de chaque choix, pas seulement le quoi.
7. Si quelque chose échoue : expliquer **en clair** ce qui s'est passé, sans jargon,
   et proposer la correction la plus simple.

---

## 4. Style de code (non négociable)

- Commentaires en **français**, orientés « pourquoi ».
- Noms du domaine métier en français (`ajouter_medicament`, `enregistrer_vente`),
  mots techniques imposés en anglais (routes, classes Textual).
- **PEP 8** : `snake_case` pour fonctions/modules, `PascalCase` pour classes.
- **Annotations de type** partout (`def obtenir_medicament(conn, medicament_id: int) -> dict`).
- Erreurs métier dédiées avec **messages en français, clairs** (`ErreurStock`,
  `ErreurVente`, `ErreurAuthentification`) — jamais de message brut de la base.
- Montants **toujours en entiers, en unités mineures de la monnaie configurée** (FCFA par défaut). Jamais de flottants pour l'argent.
- Changements **minimaux** : ne pas réécrire un fichier pour une correction d'une ligne.

---

## 5. Protocole de fin de tâche (checklist obligatoire)

Avant de déclarer une tâche terminée, le modèle vérifie dans l'ordre :

- [ ] Les tests de la tâche sont écrits et **verts** (`pytest` complet, pas seulement les nouveaux)
- [ ] Le critère « ça marche si » de la phase est vérifié (`plan-pharmacie.md`)
- [ ] Les cases correspondantes sont **cochées** dans `plan-tests.md` et `suivi-progression.md`
- [ ] Un commit git porte l'identifiant de la tâche (ex. `T1.3 stock.py`)
- [ ] L'utilisateur a vu le résultat et a validé

---

## 6. Si le plan semble devoir changer

1. **Proposer** le changement à l'utilisateur avec : la raison, l'impact, l'alternative.
2. **Ne rien modifier** tant que l'utilisateur n'a pas dit oui.
3. Une fois accepté : consigner le changement dans `plan-pharmacie.md`
   (section « Évolutions ») avant de l'appliquer.

---

## 7. Démarrage de session (rituel)

1. Relire `suivi-progression.md` : où en est-on, quelle est la prochaine tâche ?
2. Relire les tests liés dans `plan-tests.md`.
3. Annoncer à l'utilisateur : « Nous en sommes à la tâche X. Je propose de faire Y. »
4. Commencer **une seule** tâche.

---

## 8. Rappel de la cible

Une application **simple, légère, robuste**, qu'un novice comprend et maintient seul :
- simple : stdlib d'abord, une dépendance seulement si elle apporte une vraie valeur ;
- léger : démarrage instantané, peu de mémoire ;
- robuste : chaque comportement testé, erreurs claires, données jamais perdues ;
- compréhensible : tout le code, y compris la sécurité, est expliqué.
