# Passation — Super admin multi-officines

> **Lire ce fichier en entier avant de toucher au chantier.**
> Il est écrit pour un agent (ou une personne) qui n'a **aucun** autre contexte : pas de conversation précédente, pas de mémoire de session.
> Langue de travail : français. Public : Sambo, développeur novice, et les agents qui codent à sa place.

<a id="ou-on-en-est"></a>

## 1. Où on en est

| Élément | État |
|---|---|
| Produit aujourd'hui | Pharmacie 360 : caisse locale FastAPI + SQLite, terminal Textual, web tactile. Le pharmacien est l'admin de **son** officine. La console Super admin est un second programme (`console/`). |
| Suite de tests de référence | **534** tests racine et **73** tests `console/tests` sur `main` (novembre 2026, commit `986e033`). `pytest` à la racine ne collecte que `tests/` ; lancer aussi `pytest console/tests`. |
| Schéma | Officine `SCHEMA_VERSION = 12` (`serveur/core/migrations.py`). Console `SCHEMA_VERSION = 10` (`console/base_donnees.py`). |
| Ce chantier | **SA-01 à SA-21 livrés** sur `main`. Licence, remontées signées, mises à jour, maintenance, consentement, multi-officines, opérateurs. |
| Documents | [`PLAN-SUPER-ADMIN.md`](PLAN-SUPER-ADMIN.md) (cible), [`TICKETS.md`](TICKETS.md) (découpage), ce fichier (reprise). La politique d'audit partagée est `partage/politique_audit.py`. |
| Suivi | Section « Évolution Super admin » dans `suivi-progression.md` : cases SA-01 à SA-21 cochées. |
| Épique GitHub | [#73](https://github.com/Didi121/pharmacie-360/issues/73) — à fermer avec SA-07, SA-08 et SA-09, dont le code est livré mais les issues étaient restées ouvertes. |
| Prochain ticket | Aucun dans cette épique. La suite hors chantier : phase 6 (Tailscale, systemd, comptes réels) dans `suivi-progression.md`, qui demande la machine de Sambo. |
| Issues | #52 à #72 créées. **Ne pas relancer** `docs/super-admin/creer-issues.py`. |

La phase 6 historique (Tailscale, systemd, comptes réels) n'est pas terminée. Ce chantier ne la remplace pas et ne la coche pas.

<a id="decisions"></a>

## 2. Six décisions validées par Sambo

Non négociables. Ne pas les rediscuter dans une PR, un commentaire d'issue ou un ticket « pour simplifier ».

1. **Chaque officine garde son serveur local**, qui fonctionne hors ligne. La console est un programme **séparé**, en ligne. Elle reçoit l'état (version, santé, sauvegardes, erreurs, copie du journal). Il n'y a pas de serveur unique qui porterait la caisse de toutes les pharmacies.
2. **Le Super admin voit le technique et l'audit en lecture seule.** Il ne voit pas les ventes, les patients ni les prix détaillés, sauf autorisation explicite du pharmacien de cette officine (données personnelles, Bénin / APDP).
3. **Les mises à jour** sont publiées depuis la console, installées par l'officine à l'heure de fermeture, après une sauvegarde automatique, avec retour arrière automatique si ça échoue.
4. **La maintenance à distance** n'existe que si le pharmacien ouvre un accès temporaire. L'ouverture et la fermeture sont écrites dans le journal **de l'officine**.
5. **Les licences existent dès maintenant** : clé, date d'expiration, suspension depuis la console. La facturation (prix, encaissement) viendra plus tard.
6. **La pharmacie de Sambo est un client comme les autres.** Aucun passe-droit dans le code.

Les questions encore ouvertes (grâce de 14 jours, heure 22 h 30, etc.) sont dans le plan, [section 16](PLAN-SUPER-ADMIN.md#questions-ouvertes). **Tant que Sambo n'a pas répondu, appliquer le défaut écrit là.** Ne pas bloquer le ticket pour reposer la question. Noter dans `JOURNAL-PROJET.md` quel défaut a été suivi.

<a id="lecture"></a>

## 3. Ordre de lecture

1. Ce fichier.
2. L'issue GitHub du ticket choisi (elle rappelle le lien vers ici).
3. La section du plan citée par le ticket ([`PLAN-SUPER-ADMIN.md`](PLAN-SUPER-ADMIN.md)).
4. La fiche du ticket dans [`TICKETS.md`](TICKETS.md).
5. Selon ce que le ticket touche :
   - `agent.md` (règles de session, déjà lues si l'agent suit le dépôt) ;
   - `SECURITE.md` si un secret, un jeton ou le réseau est en jeu ;
   - `GUIDE-MAINTENANCE.md` §3 et §4 si le ticket touche une sauvegarde ;
   - `serveur/core/migrations.py`, `serveur/core/schema.sql`, `serveur/core/securite.py` si le ticket touche la base ou les rôles ;
   - `GLOSSAIRE.md` section « Super admin » si un mot bloque.

Ne pas relire tout le dépôt « pour se faire une idée » avant d'écrire le premier test du ticket.

<a id="prochain-ticket"></a>

## 4. Comment choisir le prochain ticket

1. Ouvrir l'épique [#73](https://github.com/Didi121/pharmacie-360/issues/73). Elle liste SA-01 à SA-21 dans l'ordre.
2. Prendre la **première issue ouverte dont les dépendances sont fermées** (colonne « Dépend de » de `TICKETS.md`).
3. S'il y en a plusieurs (par exemple #53, #54 et #55 après #52), prendre le **plus petit numéro SA**.
4. Ne pas démarrer un ticket de la phase suivante « parce qu'il a l'air plus intéressant ».
5. Un seul ticket à la fois par agent. S'il est déjà pris par une PR ouverte, prendre le suivant qui n'est pas bloqué **et** qui n'a pas de PR ouverte.
6. Ne pas relancer `docs/super-admin/creer-issues.py`. Les issues #52 à #73 existent. Un second passage créerait des doublons.

Le chantier est terminé : ne pas rouvrir SA-01. Les issues #58, #59 et #60 correspondent à du code déjà sur `main` (`console/tests/test_donnees.py`, `test_signature.py`, `test_activation.py`).

<a id="regles"></a>

## 5. Règles de travail

- **Une branche et une PR par issue.** Branche : `cursor/<sujet-court>-350c` à partir de `main` à jour (`git fetch origin main` puis branche depuis cette pointe). Ne pas empiler plusieurs tickets dans la même PR.
- **TDD.** Écrire d'abord les tests listés dans le ticket. Les voir échouer pour la bonne raison. Puis le minimum de code pour les rendre verts.
- **`pytest` racine vert** avant de pousser la PR. Commande, depuis la racine du dépôt, environnement virtuel activé : `pytest`. Si le ticket ajoute `console/tests/`, les lancer aussi et faire en sorte que la CI les lance (SA-06 décrit la séparation).
- **Ne jamais merger.** Sambo merge. Ne pas réécrire l'historique (`git push --force`, rebase qui réécrit des commits déjà poussés, `git commit --amend` d'un commit poussé) sans accord explicite de Sambo.
- **Ne pas modifier l'architecture** hors du ticket (pas de PostgreSQL, pas de cinquième rôle, pas de port ouvert sur Internet, pas de dépendance hors `cryptography` aux tickets SA-08 et SA-09).
- **Secrets.** Jamais de clé, mot de passe ou jeton dans git, dans une issue ou dans un journal. `.env` et `*.db` restent ignorés.
- **Données réelles.** Ne pas ouvrir `serveur/data/pharmacie.db` du PC de la pharmacie. Tests sur base temporaire.
- **Schéma.** Ne pas réécrire `_migration_1`. Ajouter la migration suivante. Recette : plan [§6.10](PLAN-SUPER-ADMIN.md#recette-migration).
- **Journal.** INSERT seulement. Ne pas affaiblir les triggers. Ne pas envoyer `registre_controles`.
- **Hors ligne.** `PHARMACIE_CONSOLE_URL` vide = aucun appel réseau et aucune vente bloquée. Les tests historiques n'ont pas cette variable : ils doivent rester verts sans la définir.
- **Mettre à jour les documents de suivi** dans la même PR que le code :
  - cocher la case du ticket dans `suivi-progression.md` ;
  - cocher la case dans `TICKETS.md` (ligne Issue déjà là) ;
  - ajouter une entrée en haut de `CHANGELOG.md` (sous « À venir » tant que Sambo n'a pas publié la version) ;
  - ajouter une entrée en haut de `JOURNAL-PROJET.md` (ce qui a été fait, le défaut de question ouverte suivi, la suite) ;
  - cocher les critères dans l'issue GitHub.
- **Fermer l'issue** en mettant `Closes #n` dans le corps de la PR (numéro de l'issue du ticket, pas celui de l'épique). Ne pas fermer l'épique tant que SA-21 n'est pas fermée.

<a id="fin-de-session"></a>

## 6. Fin de session

Avant de s'arrêter, même si le ticket n'est pas fini :

1. Laisser la branche poussée et la PR en brouillon ou ouverte, avec une phrase sur ce qui marche déjà et ce qui reste.
2. Mettre à jour **ce fichier**, section 1 « Où on en est » : ticket en cours, tests ajoutés, blocage éventuel, prochain geste précis (un test ou une fonction, pas « continuer »).
3. Ajouter l'entrée de `JOURNAL-PROJET.md`.
4. Ne pas cocher le ticket dans `suivi-progression.md` tant que ses critères d'acceptation ne sont pas tous vrais et que `pytest` n'est pas vert.
5. Si une question ouverte a été tranchée par Sambo autrement que par le défaut, corriger la section 16 du plan **dans la même PR** et le dire ici.

<a id="interdits"></a>

## 7. Interdits rapides

- Merger la PR.
- Envoyer le fichier `pharmacie.db`, le registre des stupéfiants, ou un `details` de vente / client / prix sans le consentement du ticket SA-18.
- Ajouter `super_admin` aux rôles de l'officine.
- Ouvrir le port 8000 sur Internet.
- Faire dépendre une vente d'un appel à la console.
- Coder un traitement spécial si le nom de l'officine est celui de Sambo.
- Commencer SA-14 (mise à jour) avant que SA-13 soit fermée, ou SA-20 avant SA-09 : respecter les blocages, pas seulement l'envie d'aller vite.

<a id="glossaire-court"></a>

## 8. Mots du chantier

Définitions complètes : `GLOSSAIRE.md`, section « Super admin ». En une ligne :

- **Officine** : une pharmacie, son PC, sa base.
- **Console** : le petit serveur de Sambo qui surveille le parc.
- **Super admin** : compte de la console, pas de la caisse.
- **Licence** : clé qui autorise une officine, avec une date de fin.
- **Remontée** : envoi signé de l'état de l'officine vers la console.
- **Accès maintenance** : porte temporaire ouverte par le pharmacien.
