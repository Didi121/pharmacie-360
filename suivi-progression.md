# Suivi de progression — Pharmacie 360

> Le plan (`plan-pharmacie.md`) décliné en tâches **vérifiables et cochables**.
> Règle : on ne commence une tâche que si la précédente est cochée ;
> on ne passe à la phase suivante que si la case « Validation de phase » est cochée.
> Les tests cités renvoient à `plan-tests.md`.

---

## État global

| Phase | Nom | État |
|---|---|---|
| 0 | Socle du projet | ✅ validée |
| 1 | Cœur métier (`serveur/core/`) | ✅ validée |
| 2 | API (`serveur/api/`) | ✅ validée |
| 3 | Client terminal (Textual) | ✅ validée |
| 4 | Client web (mobile) | ✅ validée |
| 5 | Assistant IA | 🔄 en cours |
| 6 | Mise en service | 🔄 en cours |

États possibles : ⬜ non commencée · 🔄 en cours · ✅ validée

---

## Phase 0 — Socle du projet

- [x] **T0.1** Créer le dossier `pharmacie/` avec l'arborescence du plan (`serveur/`, `client_terminal/`, `tests/`, `scripts/`) — *vérif : l'arborescence correspond au plan*
- [x] **T0.2** Créer l'environnement virtuel `.venv` et installer `requirements.txt` — *vérif : `.venv/bin/python -c "import fastapi, textual, httpx, bcrypt, jwt, dotenv"` ne produit aucune erreur*
- [x] **T0.3** Créer `.gitignore`, `.env.example`, `README.md`, `pyproject.toml` — *vérif : les 4 fichiers existent ; le README contient présentation, installation, démarrage rapide et renvoi vers le plan ; `.gitignore` exclut `.env`, `*.db` et `.venv/`*
- [x] **T0.4** `git init` + premier commit — *vérif : `git log` affiche au moins un commit*
- [x] **T0.5** `serveur/main.py` minimal : route `GET /api/sante` (état + profil monnaie) + page d'accueil web provisoire — *vérif : le serveur démarre, API-01 passe*
- [x] **T0.6** Validation de phase 0 — *vérif : le critère « ça marche si » du plan est vérifié (serveur qui démarre et répond)*

## Phase 1 — Cœur métier (`serveur/core/`)

- [x] **T1.1** `config.py` + `base_donnees.py` + `schema.sql` (les 5 tables, WAL, clés étrangères, transactions) — *vérif : la base s'initialise sans erreur (exercé par tous les tests suivants)*
- [x] **T1.2** `securite.py` : hachage bcrypt, création de compte, authentification, jetons JWT, rôles, journal — *vérif : tests SEC-01 à SEC-10 verts*
- [x] **T1.3** `stock.py` : ajouter, modifier, supprimer, rechercher, alertes, réapprovisionnement — *vérif : tests STO-01 à STO-12 verts*
- [x] **T1.4** `ventes.py` : vente transactionnelle, historique, statistiques — *vérif : tests VEN-01 à VEN-10 verts*
- [x] **T1.5** `tests/conftest.py` (base temporaire isolée) + config pytest dans `pyproject.toml` — *vérif : `pytest` s'exécute depuis la racine sans erreur d'import*
- [x] **T1.6** `scripts/demo.py` : démonstration de bout en bout sur base temporaire — *vérif : la démo s'exécute et raconte le scénario complet*
- [x] **T1.7** Validation de phase 1 — *vérif : `pytest` 100 % vert (32 tests) + démo exécutée + commit*

## Phase 2 — API (`serveur/api/`)

- [x] **T2.1** `schemas.py` : validation Pydantic de toutes les entrées — *vérif : API-12 vert (422 sur entrées invalides)*
- [x] **T2.2** `dependances.py` : connexion BD, jeton → utilisateur courant, contrôle des rôles — *vérif : API-02 vert (401 sans jeton)*
- [x] **T2.3** `routes/auth.py` : connexion + création de compte (pharmacien) — *vérif : API-03 à API-07 verts*
- [x] **T2.4** `routes/stock.py` : CRUD médicaments, alertes, réapprovisionnement — *vérif : API-08 à API-11, API-16 verts*
- [x] **T2.5** `routes/ventes.py` : ventes, historique, statistiques — *vérif : API-13 à API-15, API-17 verts*
- [x] **T2.6** `scripts/creer_compte.py` : création du **premier** compte (amorçage) — *vérif : le script crée un compte avec lequel on se connecte*
- [x] **T2.7** Validation de phase 2 — *vérif : `pytest` 100 % vert (49 tests) + scénario `curl` complet (connexion → ajout → vente → alerte) + commit*

## Phase 3 — Client terminal (`client_terminal/`)

- [x] **T3.1** `main.py` : application Textual + navigation entre écrans — *vérif : TUI-01*
- [x] **T3.2** `api_client.py` : client HTTP asynchrone vers l'API — *vérif : TUI-07 (jamais figé)*
- [x] **T3.3** Écran connexion — *vérif : TUI-02*
- [x] **T3.4** Écran accueil : menu cliquable — *vérif : TUI-05 (au moins sur cet écran)*
- [x] **T3.5** Écran stock : tableau, recherche, alertes — *vérif : TUI-03, TUI-04*
- [x] **T3.6** Écran caisse : panier + encaissement — *vérif : TUI-06*
- [x] **T3.7** Validation de phase 3 — *vérif : TUI-01 à TUI-08 cochés + commit*

## Phase 4 — Client web (`serveur/web/`)

- [x] **T4.1** `index.html` : structure mobile-first — *vérif : la page se charge (WEB-01)*
- [x] **T4.2** `style.css` : design tactile, boutons larges — *vérif : WEB-06*
- [x] **T4.3** `app.js` : appels `fetch` vers l'API, sans framework — *vérif : WEB-03 (données affichées)*
- [x] **T4.4** Écrans : connexion, tableau de bord, stock, caisse — *vérif : WEB-02, WEB-04, WEB-05*
- [x] **T4.5** Temps réel entre le terminal et le web — *vérif : WEB-07*
- [x] **T4.6** Validation de phase 4 — *vérif : WEB-01 à WEB-07 vérifiés dans un vrai navigateur (Firefox headless 360 px) + commit — reconfirmation tactile sur téléphone recommandée*

## Phase 5 — Assistant IA (`serveur/services/`)

- [x] **T5.1** `assistant.py` : interface abstraite + liste blanche de contexte (règles de confidentialité) — *vérif : IA-01, IA-03*
- [ ] **T5.2** Implémentation **Ollama** (modèle local) — *vérif : IA-02* — ⚠ code livré, testé avec un modèle factice ; 📌 **reporté par décision de l'utilisateur (2026-11-04)** — procédure d'installation prête : GUIDE-MAINTENANCE §10
- [x] **T5.3** Chat dans le terminal — *vérif : IA-04*
- [x] **T5.4** Chat sur le web — *vérif : IA-05 vérifié dans un vrai navigateur (Firefox headless) — le modèle par défaut répond « non configuré »*
- [x] **T5.5** Vérification de la remplaçabilité (Ollama → cloud en un fichier) — *vérif : IA-06*
- [ ] **T5.6** Validation de phase 5 — *vérif : IA-01 à IA-06 cochés + commit* — ⚠ en attente d'Ollama et du test navigateur

## Phase 6 — Mise en service

- [ ] **T6.1** Tailscale sur le PC et le téléphone — *vérif : SYS-01 (accès 4G, HTTPS vert)* — ⚠ procédure détaillée prête : GUIDE-MAINTENANCE §9 ; nécessite ton compte Tailscale + mot de passe sudo
- [x] **T6.2** `scripts/sauvegarde.sh` + tâche cron quotidienne — *vérif : SYS-03 — cron installé (02:00 quotidien) + sauvegarde exécutée avec succès ✓*
- [ ] **T6.3** `pharmacie.service` (systemd) : démarrage automatique — *vérif : SYS-02 (test après reboot)* — ⚠ unit validée par `systemd-analyze verify` ✓ ; commandes sudo prêtes : GUIDE-MAINTENANCE §2
- [x] **T6.4** Restauration d'une sauvegarde testée — *vérif : SYS-04*
- [ ] **T6.5** Comptes réels créés + secret `.env` fort + `scripts/reinitialiser_mot_de_passe.py` — *vérif : SYS-05, SYS-06, et le script réinitialise un mot de passe* — ⚠ .env avec secret fort créé ✓ et script testé ✓ ; restent les comptes réels (noms à décider) — commandes prêtes : GUIDE-MAINTENANCE §6
- [ ] **T6.6** Validation de phase 6 — *vérif : SYS-01 à SYS-06 cochés + commit final* — ⚠ en attente des actions ci-dessus

---

## Règles de suivi

1. **Qui coche ?** L'utilisateur (après vérification) ou le modèle (uniquement si la vérification a été exécutée sous ses yeux).
2. **Une case cochée sans vérification n'a aucune valeur** — la colonne « vérif » dit comment prouver.
3. **Git suit le travail** : le message de commit reprend l'identifiant de la tâche (ex. `T1.3 stock.py`).
4. **En cas d'imprévu** (bug, choix à faire) : on le note ici sous la tâche concernée et on en discute avant de continuer.
5. **À chaque session** : relire ce fichier, cocher ce qui est fait, annoncer la tâche suivante.

### Bilan des tâches

- Total : **45 tâches** (T0.1 → T6.6)
- Terminées : **phases 0–4 validées** ; évolutions E jusqu'à E49+ (voir sections ci-dessous)
- Tests vérifiés : **356+** (suite pytest complète ; le plan d'origine citait 76)

---

## Évolutions demandées par l'utilisateur (hors plan initial)

- [x] **E1** Profil **caissier** : encaissement depuis n'importe quel poste, menu minimal (web + terminal) — *vérif : 4 tests bonus, rôle testé en navigateur*
- [x] **E2** Module **entrées en stock** (réception de marchandise) sur le web et le terminal — *vérif : API reapprovisionner + écran stock*
- [x] **E3** Module **inventaire** : comptage → écarts journalisés (`POST /api/inventaire`) — *vérif : 3 tests bonus*
- [x] **E4** Thème **aion.bio** (monospace, noir sur blanc) sur le web, le terminal et le tableau de bord — *vérif : web 8/8 en navigateur réel après restylage*
- [x] **E5** Module **produits** : ajouter / modifier / supprimer des articles (web « 📝 Produits » + terminal « 📝 Produits », pharmacien) — *vérif : cycle complet testé en navigateur réel (ajout → modification → suppression)*

## Gestion complète de la pharmacie (2026-11-04, demandes utilisateur)

### E6 — Sécurité renforcée
- [x] **E6.1** Limite anti force-brute sur la connexion (5 échecs / 15 min → 429)
- [x] **E6.2** Révocation de session : compte supprimé → jeton refusé (401)
- [x] **E6.3** Déconnexion automatique du web après inactivité (15 min)
- [x] **E6.4** Changement de mot de passe par l'utilisateur lui-même

### E7 — Comptes et audit (interfaces)
- [x] **E7.1** Écran « 👥 Comptes » (web) : liste, création, réinitialisation de mot de passe
- [x] **E7.2** Écran « 🕵️ Journal » (web) : consultation de l'audit

### E8 — Péremption et lots (réglementaire)
- [x] **E8.1** Champs `numero_lot` + `date_peremption` sur les produits (API + formulaires)
- [x] **E8.2** Alertes de péremption (écran + tableau de bord)

### E9 — Fournisseurs
- [x] **E9.1** CRUD fournisseurs (API + écran web « 🚚 ») + rattachement aux produits

### E10 — Clients, factures normalisées MECeF, MoMo
- [x] **E10.1** Client sur la vente (nom + téléphone, fiche légère)
- [x] **E10.2** Facture normalisée par vente : numéro `F-AAAA-NNNNNNNNN`, séquentiel par année
- [x] **E10.3** Modes de paiement **espèces / MoMo / carte** + référence de transaction
- [x] **E10.4** Écran facture imprimable (web)

### E11 — Historique des ventes, retours, exports
- [x] **E11.1** Écran « 🧾 Ventes » (web) : historique avec détail
- [x] **E11.2** Annulation de vente (retour → stock restauré + audit)
- [x] **E11.3** Export CSV des ventes

### E12 — Vérifications de l'ensemble
- [x] **E12.1** Tests bonus écrits et verts (pytest complet)
- [x] **E12.2** Vérification navigateur réel (verifier_web étendu) + terminal
- [x] **E13** Encaissement **sélectif par compte** + **barre ADMIN libellée** — *vérif : 3 tests bonus + web 9/9*
- [x] **E14** **Modules par compte** : l'admin coche les modules souhaités pour chaque utilisateur (grille dans 👥 Comptes ; vide = préréglage du rôle ; la coche « caisse » contrôle l'encaissement, menu web ET terminal) — *vérif : 2 tests bonus, 96 tests verts*
- [x] **E20** **Profil assistant + case « contrôlé » partout** : 4ᵉ rôle `assistant` (assistant pharmacien) qui peut dispenser les produits contrôlés (préréglage `gerer_produits_controles`), case à cocher « contrôlé » sur le formulaire produits du terminal ET du web, migration automatique de la contrainte des rôles — *vérif : 1 test bonus, 115 tests verts, vérifié en réel*
- [x] **E25** **TVA par produit + DCI + catalogue complet** : TVA 18 % (taux global, configurable), taux par produit (`-1` = exonéré, `0` = global, sinon le %), figé à la vente (facture HT/TVA/TTC par ligne) ; champ **DCI** (substances actives) recherchable ; **12 354 médicaments** importés (81 contrôlés) ; opérateur identifié sur l'écran caisse — *vérif : 2 tests bonus, 117 tests verts, recherche « amoxi » → 126 résultats, web 9/9*
- [x] **E24** **Catalogue étendu** : importateur BDPM étendu (DCI d'abord + reste de la base, limite paramétrable) → **704 médicaments** en base (5 contrôlés) ; performances vérifiées (liste 17 ms, recherche 3 ms, web 9/9) — *vérif : suite revalidée*
- [x] **E23** **Vérification générale** : vérificateurs rendus indépendants des données (245 médicaments), suite complète revalidée — pytest 115 ✓, web 9/9 ✓, terminal 7/7 ✓, réactivité ✓, CI GitHub verte ✓
- [x] **E22** **Import BDPM/ANSM (base publique des médicaments)** : `scripts/importer_bdpm.py` importe la sélection (code = CIP13, forme, dosage, prix TTC convertis en FCFA) et **détecte automatiquement les produits contrôlés par leur composition** (codéine, tramadol…) — *vérif : 242 spécialités importées, 4 contrôlés détectés*
- [x] **E21** **Journal d'audit filtrable** : filtre par personne et par action dans 🕵️ Audit + bouton 🕵️ « tracer » sur chaque compte (qui a fait quoi, quand, en un clic) — *vérif : 1 test bonus*
- [x] **E19** **Durcissement inspiré d'officine-erp** : produits **contrôlés** (stupéfiants/psychotropes) avec permission `gerer_produits_controles` (refusée au caissier par règle réglementaire), **désactivation de comptes** (401 uniforme + sessions révoquées), **audit append-only** (triggers SQLite), **secret obligatoire ≥ 32 caractères en production**, **CI GitHub Actions** (pytest à chaque push) — *vérif : 5 tests bonus, 113 tests verts, vérifié en réel*
- [x] **E18** **CSV + réception guidée + fiscalité** : export CSV des commandes/suggestions, import CSV pour créer une commande (`code;quantite`) et pour remplir une réception (`code;quantite;lot;peremption`) ; réception d'une commande émise aux **quantités réelles** (lot + péremption par ligne, journalisée avec le n° de commande) ; **TVA 18 %** (HT/TVA/TTC sur chaque facture, configurable), **marges exactes** (prix d'achat figé à la vente, marge du jour + TVA collectée au tableau de bord), changements de prix journalisés (ancien → nouveau) — *vérif : 7 tests bonus, 108 tests verts, web 9/9*
- [x] **E17** **Entrée en stock avec traçabilité** : fournisseur + n° de lot + péremption capturés à la réception (web ET terminal), journalisés — *vérif : 2 tests bonus, entrée réelle testée, 101 tests verts*
- [x] **E16** **Permissions par opération** : chaque écriture (ajouter/modifier/supprimer produit, entrée en stock, inventaire, annulation de vente, comptes, fournisseurs, commandes) est une permission cochable par compte dans 👥 Comptes ; les lectures (historique, journal, stats…) suivent les modules — *vérif : 3 tests bonus, 99 tests verts*
- [x] **E15** **Commandes fournisseurs** : préparation (brouillon → envoyée → reçue = entrée en stock automatique), **suggestion automatique de fin de journée** (besoin = max(seuil × 2, ventes 7 j), cron 22:30 + à tout moment dans 📦 Commandes) — *vérif : 5 tests bonus, suggestion journalière exécutée avec succès*

## Évolutions proposées (issue #3, 2026-11-04)

Cinq évolutions proposées pour la suite (résumées dans l'issue #3). E26 et E27 sont
implémentées (E27 demandée dans l'issue #5) ; les trois dernières attendent le choix
de l'utilisateur.

- [x] **E26** **Rapport de caisse du jour** : dans l'écran caisse (web), un bloc récapitule
  les encaissements valides du jour par mode de paiement (💵 espèces / 📱 MoMo / 💳 carte)
  et les annulations du jour (nombre + montant remboursé), imprimable pour rapprocher le
  tiroir-caisse à la fermeture — *vérif : 4 tests bonus, suite complète verte*
- [x] **E27** **Valeur du stock au prix d'achat** : le tableau de bord affiche la valeur
  totale du stock, chaque article valorisé à son **prix d'achat courant** — la même
  référence que les marges, qui figent ce prix à la vente (assurance, déclarations) —
  *vérif : 1 test bonus, suite complète verte*
- [x] **Relance fournisseurs** : `GET /api/commandes/relances` et indicateur
  `en_retard` sur la liste — commandes « envoyée » sans réception depuis 7 jours,
  visibles dans 📦 Commandes (web et terminal) — *vérif : `tests/test_commandes.py`*
- [ ] **Proposée — Produits dormants** : repérer les articles sans vente depuis 30 jours
  pour les écouler avant péremption — *en attente du choix de l'utilisateur*
- [ ] **Proposée — Ordonnances** : saisie d'une ordonnance (médecin, date, articles
  prescrits) — *à cadrer ensemble : règles et périmètre à décider*

## Évolution issue #7 — Journal d'audit complet (2026-11-04)

- [x] **E28** **Journal d'audit complet** : journalisation de toutes les opérations
  vérifiée (entrées en stock, inventaires, ventes, annulations, réceptions de commande,
  comptes, changements de prix… — tout était déjà tracé) ; **pagination** de l'écran web
  « 🕵️ Audit » (« Voir plus » au-delà des 200 entrées, filtres conservés) ; **écran
  terminal « 🕵️ Journal »** (Textual) avec filtres personne/action et « Voir plus »,
  accessible selon le module « journal » comme sur le web — *vérif : 7 tests bonus,
  131 tests verts, terminal vérifié de bout en bout*

## Évolution issue #8 — Analyse et export des ventes (2026-11-04)

- [x] **E29** **Analyse des ventes** (périmètre réduit par l'utilisateur : les ventes
  uniquement, déjà en table ; les entrées en stock et les inventaires attendront le
  chantier B de l'issue #12) : écran web « 🧾 Ventes / factures » enrichi de **filtres**
  (période, produit, client, mode de paiement, opérateur), **totaux** (nombre de ventes,
  total, marge, quantités — ventes validées uniquement, les annulées restent visibles et
  marquées), **regroupements** (par mode de paiement, par jour, meilleures ventes, par
  opérateur) et **export CSV enrichi** (facture, client + téléphone, articles détaillés,
  total, marge, paiement, référence, statut — mêmes filtres que l'écran). **Revue
  corrigée** : le filtre produit ne somme plus que les lignes du produit demandé (panier
  mixte), le CSV neutralise les débuts de formule (=, +, -, @), l'export refuse au-delà
  de 10 000 ventes avec un message clair (pas de coupure silencieuse) — *vérif :
  18 tests bonus, 149 tests verts, web vérifié en navigateur réel*

## Évolution issue #11 — Chantier A : autorisations explicites (2026-11-04)

- [x] **E30** **Autorisations explicites par rôle** (audit officine-erp ↔ P360) :
  colonnes `modules_explicites` / `permissions_explicites` (0 = préréglage du rôle,
  1 + liste vide = aucune opération — décocher la dernière case n'écrase plus rien) ;
  le préréglage de l'assistant ne contient **plus** `gerer_produits_controles` (case à
  cocher, pas un droit de naissance) ; les cases s'appliquent à **tous les rôles** (plus
  de court-circuit pharmacien dans `exiger_permission`/`exiger_module`, la caisse, les
  contrôlés et les statuts de commande) ; **protection du dernier pharmacien actif**
  (refus de lui retirer `gerer_acces` et refus de le désactiver) ; **une seule permission
  d'administration `gerer_acces`** (création, modules, permissions, activation,
  réinitialisation de mot de passe — les permissions `creer_compte` et
  `reinitialiser_mot_de_passe` sont supprimées) ; le web suit les modules pour tous les
  rôles et la réponse de connexion renvoie les permissions — *vérif : 17 tests bonus,
  166 tests verts*

## Évolution issue #14 — Chantier D : horloge unique, facture interne, avoirs (2026-11-04)

- [x] **E31** **Horloge unique `Africa/Porto-Novo`** : le jour de caisse, l'année des
  numéros, le rapport de caisse et les statistiques partagent la même heure locale
  (UTC+1, `serveur/core/horloge.py`) — une vente enregistrée entre minuit et 1 h au
  Bénin (23 h UTC) compte pour le jour de caisse entamé, plus jamais pour la veille ;
  le numéro de facture ne dépend plus de l'heure du PC. **`sqlite3.connect(..., timeout=5)`**
  sur la connexion du serveur et le script de sauvegarde (une base verrouillée fait
  attendre jusqu'à 5 s). **Libellé « Facture interne »** (web + terminal) : ce n'est pas
  une MECeF — pas d'IFU, de NIM, de SECeF ni de QR tant que l'API DGI n'est pas
  branchée, `F-AAAA-NNNNNNNNN` reste un compteur local. **Avoir `A-AAAA-NNNNNNNNN`**
  créé à l'annulation et lié à la facture (table `avoirs`, séquence distincte : le
  numéro de la facture n'est jamais réutilisé, un seul avoir par facture), visible au
  détail de la vente et dans la notification d'annulation. **TVA non touchée** (la
  règle « 0 = 18 % » attend le chantier G) — *vérif : 18 tests bonus, suite complète
  verte, web vérifié en navigateur réel, captures avant/après dans `captures/`*

## Évolution issue #12 — Chantier B, PR 2/3 : lots et FEFO (2026-11-05)

- [x] **E32** **Table `lots` + FEFO** : le stock affiché est la somme des lots ;
  un article qui a déjà un stock réel reçoit un **lot d'ouverture** (jamais remis
  à zéro) ; une réception ou une entrée exige lot et péremption ; la vente sort
  le lot qui périme en premier et **refuse un lot périmé** ; `changer_statut(recue)`
  n'entre plus le stock (seul « réceptionner ») ; le stock ne se règle plus par
  modification du produit, seulement par inventaire, entrée ou vente ; annulation
  restaure un lot — *vérif : 6 tests bonus, 198 tests verts*

## Coefficient du prix public (2026-11-05)

- [x] **E33** **Prix public × 1,31** : `prix_public()` calcule l'arrondi au franc
  de l'achat × 1,31 (entiers, 131/100). Saisie d'achat sans prix de vente → PPV
  calculé. Prix de vente explicite conservé. Web et terminal proposent le public
  au fil de la saisie — *vérif : tests `test_prix_public_*` verts*

## Évolution issue #13 — Chantier C : sessions révocables côté serveur (2026-11-05)

- [x] **E34** **Table `sessions` + jti** : chaque jeton porte un `jti` aléatoire et
  une ligne en base (`utilisateur_id`, `jti`, `expire_le`, `revoquee_le`,
  `derniere_activite`) ; créée automatiquement au démarrage sur les bases existantes
  (anciens jetons sans `jti` refusés → reconnexion unique) — *vérif : tests
  SEC-11 à SEC-18, API-23*
- [x] **E35** **Révocation** : la connexion ouvre la ligne (et clôture les sessions
  déjà expirées du compte) ; la déconnexion (nouvelle route `POST /api/auth/deconnexion`,
  appelée par le bouton « sortie » du web), le changement de mot de passe, la
  réinitialisation et la désactivation révoquent les sessions concernées — *vérif :
  tests SEC-14, SEC-19 à SEC-23, API-18 à API-20*
- [x] **E36** **Inactivité contrôlée par le serveur** : chaque requête rafraîchit
  `derniere_activite` ; un jti resté sans requête au-delà de `PHARMACIE_INACTIVITE`
  (15 min par défaut) est rejeté (401). Le minuteur local du web (ancien E6.3) est
  retiré — *vérif : tests SEC-13, SEC-15 à SEC-17, API-21 à API-22*
- [x] **E37** **Jeton en `sessionStorage` côté web** : le jeton disparaît à la
  fermeture de l'onglet au lieu de survivre dans `localStorage` ; le terminal garde
  le sien en mémoire (inchangé, comme demandé) — *vérif : WEB-08 (navigateur réel)*

*Vérif chantier C : 20 tests bonus (SEC-11 à SEC-24 + API-18 à API-23), suite
complète verte (265 tests), WEB-08 vérifié en navigateur réel avec captures.*

## Évolution issue #30 — Chantier J : réception multi-lots par produit (2026-11-05)

- [x] **E38** **Réception web multi-lots** : dans la réception d'une commande,
  chaque ligne de produit propose « + Ajouter un lot » (lot, péremption, quantité
  par lot) ; le total reçu par produit est affiché et comparé au commandé
  (⚠ si différent, jamais bloquant tant que chaque quantité > 0) ; la validation
  envoie une ligne PAR LOT (le backend existant les traite) ; le CSV de réception
  (`code;quantite;lot;peremption`) crée un lot par ligne du même code (plus
  d'écrasement), documenté dans l'aide du formulaire — *vérif : API-24, API-25,
  captures avant/après en navigateur réel*
- [x] **E39** **Terminal aligné + fournisseur visible** : l'écran terminal d'entrée
  en stock accepte un lot par entrée (répéter pour plusieurs lots du même article,
  expliqué à l'écran) et vide lot/péremption après chaque entrée réussie ;
  `GET /api/medicaments` renvoie `fournisseur_nom` en plus de `fournisseur_id`,
  affiché dans la liste stock, les entrées et le détail produit du web — *vérif :
  API-26 à API-28, TUI-09, captures avant/après en navigateur réel*

*Vérif chantier J : 6 tests bonus (API-24 à API-28 + TUI-09), suite complète verte
(271 tests), captures avant/après dans `captures/reception-*.png`.*

## Évolution issue #16 — Chantier F : registre des stupéfiants, append-only (2026-11-05)

- [x] **E40** **Classification réglementaire à trois listes** : le booléen
  `controle` est remplacé par le champ `liste` (« 1 » = sur ordonnance,
  « 2 » = libre, « stupéfiants » = registre obligatoire). Migration des bases
  existantes : `controle = 1` → « stupéfiants », `controle = 0` → liste vide
  (décision utilisateur : à classer plus tard), colonne `controle` retirée
  (table reconstruite, mêmes identifiants). Le formulaire produit (web et
  terminal) et les listes affichent la classification au lieu de la case
  « contrôlé » ; l'import BDPM détecte les stupéfiants par leur composition —
  *vérif : REG-08, API-33, tests import mis à jour*
- [x] **E41** **Vente de stupéfiant sous grille officielle** : pour
  `liste = stupéfiants`, la vente exige la grille complète (date de
  prescription, numéro d'ordonnance, prescripteur nom/n°/contact/qualité,
  formation sanitaire, malade ou mandataire — une zone), chaque champ vide
  refusé avec un message français ; les règles existantes (permission
  « gerer_produits_controles », caissier interdit, inventaire refusé sans
  permission) s'appliquent à `liste = stupéfiants` uniquement — *vérif :
  REG-01, API-29, API-32*
- [x] **E42** **Registre append-only dans la transaction de la vente** : table
  `registre_controles` écrite dans la MÊME transaction que la vente (si la ligne
  ne s'écrit pas, la vente n'existe pas et le stock ne bouge pas) ; numéro
  séquentiel jamais réutilisé (compteur incrémenté dans la transaction, pas de
  lire-puis-écrire) ; recopies figées : spécialité, DCI, forme, dosage, liste,
  quantité, prix unitaire entier, lot (`lot_id`, `numero_lot`,
  `date_peremption`), auteur (identifiant + nom), date de dispensation = date
  de la vente ; aucune clé étrangère vers la table (supprimer compte, produit,
  lot ou vente ne change rien) ; triggers SQLite : tout UPDATE (y compris vers
  NULL) et tout DELETE interdits ; annuler la vente AJOUTE une seconde ligne
  liée à la première avec la quantité rendue — *vérif : REG-02 à REG-07, REG-09*
- [x] **E43** **Comptoir et consultation** : le comptoir (web et terminal)
  saisit la grille pour chaque ligne « stupéfiants » avant l'encaissement ;
  consultation en lecture seule `GET /api/registre-controles` sous la
  permission « gerer_produits_controles » (écran web « 📒 Registre
  stupéfiants » + écran terminal), 401/403 sinon — *vérif : API-30, API-31,
  TUI-10, TUI-11, captures avant/après en navigateur réel*

*Vérif chantier F : tests REG (core) + API-29 à API-33 + TUI-10/TUI-11, suite
complète verte, captures avant/après dans `captures/registre-*.png`.*

## Évolution issue #33 — Chantier K : réception et entrée — prix d'achat, prix public, AIB (2026-11-05)

- [x] **E44** **Une seule validation + prix sur chaque ligne reçue** : entrée
  (`POST /medicaments/{id}/reapprovisionner`) et réception
  (`POST /commandes/{id}/receptionner`) acceptent `prix_achat_min`,
  `prix_vente_min` (prix public) et `montant_ht_min` facultatifs ; un seul POST
  applique stock + prix + journal dans la même transaction (aucun brouillon ni
  confirmation). Achat saisi → met à jour le produit et le `prix_achat_min` du
  lot reçu ; PP saisi → valeur exacte conservée ; PP vide + achat saisi →
  achat × 1,31 (arrondi au franc) ; journal : ancien → nouveau prix en plus de
  l'entrée de stock (avant/apres). Permissions : PP toujours saisissable pour
  qui a `entree_stock` / `recevoir_commande` ; achat et HT appliqués seulement
  avec `voir_prix_achat` (sans elle, ils sont ignorés : l'entrée réussit, les
  prix d'achat ne bougent pas). Web et terminal alignés — *vérif : API-34 à
  API-40, TUI-12, TUI-13*
- [x] **E45** **AIB paramétrable sur les factures fournisseurs** : taux en
  configuration (comme `PHARMACIE_TVA`) — `PHARMACIE_AIB_MARCHANDISES_IFU`
  (1 % par défaut, HT marchandises avec IFU), `PHARMACIE_AIB_PRESTATIONS_IFU`
  (3 %, usage futur), `PHARMACIE_AIB_SANS_IFU` (5 %) — exposés via
  `/api/sante`. Chaque entrée/réception enregistre HT, TVA (taux du produit,
  -1 = exonéré), AIB et TTC dans la même transaction (tables
  `factures_fournisseurs` + `lignes_facture_fournisseur`, montants entiers
  FCFA, jamais de flottant) ; HT saisi ou calculé (quantité × achat appliqué) ;
  le fournisseur porte un indicateur **IFU actif** (défaut actif → 1 %,
  désactivé → 5 %), réglable sur sa fiche (web). Le bloc « fiscal » de la
  réponse ne part qu'avec `voir_prix_achat` — *vérif : API-41 à API-47*

## Évolution issue #17 — Chantier G : journal figé, TVA, vente sans prix (2026-11-05)

- [x] **E48** **Journal figé** : plus de clé étrangère sur `journal.utilisateur_id`
  + colonne `utilisateur_nom` (nom recopié à l'écriture). Supprimer un compte ne
  change JAMAIS la ligne d'audit (identifiant + nom figés) ; le trigger append-only
  interdit tout UPDATE de ces colonnes, y compris mettre `utilisateur_id` à NULL
  (seul le SET NULL automatique d'une suppression de compte passait) ; migration
  automatique (table reconstruite, noms recopiés depuis les comptes existants) ;
  le filtre par auteur lit le nom figé — *vérif : tests `test_journal_compte_supprime.py`*
- [x] **E47** **Sémantique TVA (décision qui prime)** : les `tva_taux = 0` existants
  migrés vers **-1 (exonéré)** ; **défaut d'un médicament neuf = -1** ; la facture
  applique **uniquement le taux saisi sur le produit** (-1 = exonéré, seul un taux
  explicite 18, 5, … est taxé, 0 refusé avec un message clair) ; les lignes de vente
  figées à 0 reçoivent le taux global EN CLAIR (18) : les factures déjà émises
  gardent exactement leurs chiffres ; web et terminal : « vide = exonéré » —
  *vérif : tests `test_tva_exoneree_et_vente_sans_prix.py`, captures `tva-*.png`*
- [x] **E46** **Vente sans prix refusée** : une ligne dont `prix_vente_min` est 0
  est refusée AVANT toute écriture (plus de facture nulle), message en français ;
  rien n'est écrit (vente, stock, audit) si une seule ligne du panier est à 0 —
  *vérif : tests core + API (`test_vente_sans_prix_refusee_api`)*

*Vérif chantier G : 17 tests nouveaux/adaptés (journal figé + migration, TVA
migration/défaut/refus de 0/facturation, vente sans prix), suite complète verte
(322 tests), captures avant/après dans `captures/tva-*.png` et
`captures/tva-terminal-*.png`.*

## Évolution issue #42 — Chantier O : formulaires réception/entrées aérés, libellés visibles (2026-11-06)

- [x] **E49** **Formulaires aérés avec libellés visibles** : sur l'écran
  Entrées et le formulaire de réception, chaque champ (Quantité, N° de lot,
  Péremption, Achat si `voir_prix_achat`, Prix public, Montant HT) porte son
  libellé au-dessus — plus de devinette de placeholder. Les blocs de saisie
  passent en grille (écart 0,6 rem ≥ 0,5 rem, colonnes adaptées au contenu) :
  deux champs par ligne sur un téléphone de 360 px, une ligne aérée sur
  bureau ; la ligne de l'écran Entrées empile le nom de l'article au-dessus
  des champs. Chaque lot reçu forme son propre bloc bordé, le bouton
  « + Ajouter un lot » occupe toute la largeur et le total reçu/commandé est
  souligné en gras. Les comportements ne changent pas (aucun test métier
  modifié) — *vérif : suite complète verte (349 tests), captures avant/après
  en navigateur réel `captures/chantier-o-*.png` (mobile 360 px réels + bureau
  1280 px), aucun défilement horizontal à 360 px, WEB-11*


## Évolution issue #43 — Chantier P : TVA ajustable à la réception/entrée (2026-11-06)

- [x] **E50** **TVA ligne** : à la réception et à l'entrée, choix « taux du produit » /
  « exonéré » / taux saisi (1–100). Ne modifie jamais le produit. Journal note
  l'ajustement — *vérif : `tests/test_tva_ligne_reception.py`*

## Évolution issue #46 — Chantier R : migrations numérotées (2026-11-06)

- [x] **E51** **`PRAGMA user_version`** + `serveur/core/migrations.py` (version 1 =
  état courant) — *vérif : `tests/test_migrations.py`*

## Évolution issue #45 — Chantier Q : documentation de pilotage (2026-11-06)

- [x] **E52** **README / CHANGELOG / suivi / JOURNAL** alignés sur le code réel

## Correctifs du comptoir (2026-11-09)

- [x] **Fiche produit** : modification au PC réussie (le stock n'est plus envoyé) ;
  au téléphone, stock / lot / péremption figés sur une fiche existante
- [x] **TVA de ligne** à l'entrée en stock du PC (taux du produit, exonéré, taux saisi)
- [x] **Menu du PC** : Produits, Alertes (module tableau) et Assistant suivent les cases,
  pour tous les rôles
- [x] **Guide** : facture interne, réception (pas le statut « reçue ») pour entrer le stock,
  comptes de tests sans le décompte d'origine 39/45 · 73/76 présenté comme l'état actuel

## Commande groupée chez un grossiste (2026-11-11)

- [x] **E53** **Tout commander chez un même grossiste** : sélecteur unique appliqué
  à toutes les lignes de la suggestion de fin de journée ; exception par ligne
  (« autre grossiste ») pour les ruptures / non disponibilités ; résumé en direct
  des commandes à créer ; retour aux grossistes habituels des fiches. Le
  rafraîchissement automatique de 10 s est **suspendu pendant la saisie** (les
  quantités, lignes décochées, grossistes et réceptions en cours ne sont plus perdus) — *vérif :
  scénario navigateur réel sur base temporaire (tout chez UBIPHARM → exception
  LABOREX → 2 commandes créées), capture `captures/commande-groupee.png`, suite pytest
  complète verte*

## Brouillons modifiables et confort du PC (2026-11-11)

- [x] **E54** **Brouillons de commande modifiables** : bouton ✏️ sur les
  commandes en brouillon, formulaire prérempli, changement de grossiste,
  quantités ajustables, ajout / retrait d'articles ; enregistrement atomique
  via `PUT /api/commandes/{id}` ; stock intact ; refus après envoi / réception ;
  journal `modification_commande` — *vérif : 4 tests API dédiés, suite complète
  364 passed*
- [x] **E55** **Tableau de bord sans clignotement** : le rafraîchissement de 10 s
  met à jour les valeurs sans les vider au préalable (plus de « — » temporaires,
  garde anti-requêtes superposées, listes mises à jour seulement si elles changent)
- [x] **E56** **Champ Fournisseur de la fiche produit** : relié à la base des
  fournisseurs (le sélecteur restait vide), choix conservé pendant le
  rafraîchissement, mise à jour après ajout / modification d'un fournisseur —
  *vérif : scénario navigateur réel (Firefox headless, base temporaire)*

## Entrées en stock rapides (2026-11-11)

- [x] **E57** **Onglet Entrées allégé** : l'écran ne demande plus que **50
  articles** (`GET /api/medicaments?limite=50`, 0 = tout pour les exports) au
  lieu des 12 354 fiches ; recherche différée de 350 ms ; rafraîchissement
  automatique suspendu sur cet écran ; fournisseur sélectionnable et conservé ;
  quantités, lots, péremptions et prix préservés pendant un rechargement ; ligne
  remise à zéro après validation — *vérif : navigateur réel sur copie de la base
  (12 354 articles : 4,97 Mo / 327 ms sans limite → 19,6 Ko / 6 ms avec limite ;
  50 lignes en 436 ms ; fournisseur et saisie conservés après 12 s ; stock
  18 → 20 lors d'une validation), `tests/test_stock.py` +
  `tests/test_api.py` → 49 passed, suite complète **366 passed***
- [x] **Écran Stock** : demande au serveur 501 articles (500 affichés) au lieu de
  toute la base.

## Terminal moderne (2026-11-11)

- [x] **E58** **Icônes du terminal** : catalogue unique
  (`client_terminal/widgets/icones.py`), Nerd Font ou Unicode étroit,
  `PHARMA_ICONES=nerd|unicode|aucune|auto`. Plus d'emoji larges —
  *vérif : `tests/test_icones_terminal.py` (chasse 1, repli hors terminal)*
- [x] **E59** **Thème sombre et chrome** : thème « sambo », barre latérale,
  barre d'état (utilisateur, rôle, serveur, heure Porto-Novo), palette Ctrl+P
  filtrée par les modules du compte — *vérif : `tests/test_ecrans_tui.py`
  (pilot Textual, écrans montés, raccourcis 1–7 / F2–F4 / Échap conservés)*
- [x] **E60** **Badges de stock** : RUPTURE, BAS, J-n, PÉRIMÉ, horizon 180 jours
  aligné sur `GET /api/peremptions` — *vérif : tests badges + captures
  `captures/tui-moderne-{accueil,stock,caisse}-{avant,apres}.svg`,
  suite complète **377 passed***

## Évolution Super admin multi-officines (2026-11-11)

Plan et passation : PR #51 (`docs/super-admin/`), épique #73. Ordre imposé :
premier ticket ouvert et non bloqué, une branche et une PR par ticket, sans merge.

- [x] **E61 — SA-01 (issue #52) Identité locale de l'officine** : table
  `officine` (une ligne, `id = 1`), `id_public` UUID stable, nom / ville / pays
  (défaut Bénin), schéma **v2** avec migration idempotente ; `GET` / `PUT
  /api/officine` sous `gerer_acces`, journal `identite_officine` ; écran « Mon
  officine » dans Comptes — *vérif : `tests/test_officine_identite.py` (7 tests),
  suite complète **384 passed***
- [x] **E62 — SA-02 (issue #53) Licence locale, sans bloquer la caisse** :
  table `licence_locale` (schéma v3), clé `P360-XXXX-XXXX-XXXX` validée,
  empreinte SHA-256 + aperçu seuls, statut `en_attente`, aucun appel réseau,
  journal `licence_enregistree`, écran de saisie dans Comptes ; une vente
  réussit pendant l'attente — *vérif : `tests/test_licence_locale.py`
  (11 tests), navigateur réel sur copie de la base, suite complète
  **395 passed***
- [x] **E63 — SA-03 (issue #54) Instantané de santé** : fichier `VERSION`
  (`0.3.0`) lu par FastAPI, table `instantanes_sante` (schéma v4, 48 lignes au
  plus), module `serveur/core/sante.py` (mesures locales, aucun socket, codes
  d'erreur fermés), `GET /api/officine/sante` sous `gerer_acces` ; santé
  publique inchangée — *vérif : `tests/test_sante_instantane.py` (9 tests),
  serveur réel sur copie de la base, suite complète **404 passed***
- [x] **E65 — SA-04 (issue #55) Trace locale des sauvegardes** : table
  `evenements_sauvegarde` (schéma v5), nom relatif + succès/échec + taille +
  empreinte SHA-256 + code fermé, journal `sauvegarde` ; le script trace après
  la copie, conserve la copie si la trace échoue et garde la rotation des 30 —
  *vérif : `tests/test_sauvegardes_trace.py` (7 tests, dont le script complet),
  suite complète **411 passed***
- [x] **E66 — SA-05 (issue #56) File de remontée hors ligne** : table
  `file_remontee` (schéma v6), clé UUID UNIQUE, type fermé, charge JSON,
  `envoye_le` / tentatives / prochaine tentative / code fermé ; santé et
  sauvegardes empilées dans la même transaction, vente inchangée ; URL console
  vide = aucun socket, lignes conservées ; charge > 64 Ko marquée
  `charge_trop_grosse` et jamais envoyée — *vérif :
  `tests/test_file_remontee.py` (9 tests), suite complète **420 passed***
- [x] **E67 — SA-06 (issue #57) Socle de la console** : dossier `console/`
  (FastAPI, port 8100, base `console/data/console.db`, secret
  `CONSOLE_SECRET`), santé exacte `{"etat":"ok","service":"console"}`,
  table `operateurs` + bcrypt, login JWT et 401 uniforme, script
  `console.scripts.creer_operateur`, aucun import de `serveur`, CI séparée —
  *vérif : `console/tests/` (9 tests), suite racine **420 passed***
- [x] **E68 — SA-07 (issue #58) Données console : officines, licences,
  journal** : tables `officines` (`id_public` UUID UNIQUE), `licences`
  (empreinte SHA-256 UNIQUE, aperçu, formule, statut, expiration) et
  `journal_console` (triggers append-only, opérateur copié) — schéma console
  v2 ; émission d'une clé `P360-…` affichée une fois, script
  `console.scripts.creer_licence` — *vérif :
  `console/tests/test_donnees.py` (8 tests), console **17 passed**, racine
  **420 passed***
- [x] **E70 — SA-08 (issue #59) Authentification mutuelle** : chaîne
  canonique 5 lignes, signatures Ed25519 base64, clé privée console
  `console/data/cles/console.key` (0600, dossier 0700, ignorée par git),
  table `nonces` (oubli 24 h) et colonne `officines.cle_publique` — schéma
  console v3 ; `POST /api/remontees` refuse d'un 401 uniforme (horloge
  > 5 min, nonce rejoué, mauvaise clé, corps modifié) et signe la réponse
  `X-Signature-Console` ; `cryptography` uniquement côté console — *vérif :
  `console/tests/test_signature.py` (15 tests, vecteur figé), console
  **32 passed**, racine **420 passed***
- [x] **E71 — SA-09 (issue #60) Activation de la licence** :
  `POST /api/activation` côté console (clé de licence + clé publique Ed25519
  + `id_public`/nom/ville), **401 « Clé refusée. »** uniforme, **409** si la
  licence est déjà liée à une autre clé, rejeu idempotent sans deuxième
  officine, limite **5 échecs / 15 min** ; schéma console **v4**
  (`officines.ville`) — côté officine, clé privée
  `serveur/data/cles/officine.key` (`0600`, dossier `0700`, ignorée par
  git), `POST /api/officine/activation` avec seconde saisie, URL vide =
  « Console non configurée. », épinglage de `officine.cle_publique_console`
  non remplaçable (schéma **v7**), formulaire web avec champ vidé après
  l'appel, HTTPS obligatoire pour console distante (HTTP loopback seulement)
  et `cryptography>=43` ajoutée à la racine — *vérif :
  `console/tests/test_activation.py` (12 tests) et
  `tests/test_activation_locale.py` (14 tests, console uvicorn temporaire),
  console **44 passed**, racine **434 passed***
- [x] **E72 — SA-10 (issue #61) Remontée de la santé et des sauvegardes** :
  `serveur/core/signature.py`, envoi signé Ed25519 depuis
  `serveur/core/file_remontee.py` vers `POST /api/remontees` (types
  `sante`/`sauvegarde` uniquement) quand l'URL console est renseignée et la
  licence locale active ; réessais 30 s / 2 min / 10 min / 1 h / 6 h,
  réponse vérifiée, 401 « Licence suspendue » → licence locale suspendue ;
  console : schéma **v5**, table `remontees` avec
  `UNIQUE(officine_id, cle_idempotence)`, licence active vérifiée avant
  stockage, rejeu idempotent — *vérif : `tests/test_remontee_envoi.py`
  (7 tests), console **44 passed**, racine **441 passed***
- [x] **E73 — SA-11 (issue #62) Copie filtrée du journal d'audit** : liste
  blanche exacte du plan §8.1 dans `serveur/core/file_remontee.py`, colonne
  `journal.remonte_le` (schéma **v8**) et trigger append-only conservé,
  `empiler_audit()` et envoi des lignes `audit`, console : schéma **v6**,
  table `copies_journal` `UNIQUE(officine_id, journal_id)`,
  `GET /api/journal/{id_public}` en lecture seule — *vérif :
  `tests/test_remontee_audit.py` (5 tests) +
  `console/tests/test_remontees_audit.py` (3 tests), console **47 passed**,
  racine **446 passed***
- [x] **E74 — SA-12 (issue #63) Écran console : parc et dernière remontée** :
  `console/routes/officines.py` (`GET /api/officines` et
  `GET /api/officines/{id_public}`), `console/parc.py` `resume_officines()`,
  données techniques uniquement, isolation des copies d'audit — *vérif :
  `console/tests/test_officines.py` (4 tests), console **51 passed**, racine
  **446 passed***
- [x] **E75 — SA-13 (issue #64) Paquet de mise à jour signé** :
  `console/paquets.py` construit l'archive `.tar.gz` avec exclusions
  (`.git`, `.venv`, `.env`, `serveur/data/`, `console/data/`, `*.db`,
  `captures/`), manifeste JSON signé avec clé de publication Ed25519 dédiée,
  empreinte SHA-256 ; console : schéma **v7**, table `paquets`
  (`version` UNIQUE, `retire_le`) ; routes opérateur
  `POST /api/paquets`, `GET /api/paquets`,
  `POST /api/paquets/{version}/retirer` ; route officine signée
  `GET /api/paquets/{version}/telecharger` avec vérification de la signature,
  du nonce, de la licence active et de l'empreinte ; archive modifiée → 500,
  paquet retiré → 410 — *vérif : `console/tests/test_paquets.py`
  (10 tests), console **61 passed**, racine **446 passed***
- [x] **E76 — SA-14 (issue #65) Installation à la fermeture, sauvegarde, retour arrière** :
  `serveur/core/mise_a_jour.py` : fenêtre 22 h 30–00 h 30 Porto-Novo, blocage
  si session active, téléchargement signé, vérification empreinte/signature,
  sauvegarde hors rotation, extraction dans `releases/<version>/`, migrations,
  basculement `courant`, vérification santé, rollback automatique ; schéma
  serveur **v9** avec `officine.cle_publique_publication_console` épinglée à
  l'activation ; `serveur/api/routes/maj.py` `POST /api/maj/installer`
  (permission `gerer_acces`) — *vérif : `tests/test_mise_a_jour.py`
  (14 tests), console **61 passed**, racine **460 passed***
- [x] **E77 — SA-15 (issue #66) Compte-rendu de mise à jour** :
  type `mise_a_jour` envoyé par la file signée ; charge fermée
  (`version`, `statut`, `code`) sans exception ; console : schéma **v8**,
  table `deploiements` idempotente par officine et clé de remontée, statuts
  `reussi` / `retour_arriere` ; `resume_officines()` et le détail exposent
  `derniere_mise_a_jour` — *vérif : tests compte-rendu succès/rollback,
  rejeu, envoi signé et écran de parc, console **64 passed**, racine
  **461 passed***
- [x] **SA-16 (issue #67)** Accès maintenance ouvert par le pharmacien :
  table `acces_maintenance` (schéma **v10**), `POST /api/maintenance/acces`
  (motif ≥ 10 car., durée ≤ 120 min, `gerer_acces`), jeton
  `Authorization: Maintenance …` (empreinte seule en base), routes
  `/api/maintenance/sante|journal|sauvegarde`, refus des ventes et écritures
  métier, journal `ouverture_acces_maintenance` / `fermeture_acces_maintenance`
  — *vérif : `tests/test_maintenance_acces.py` (8), racine **485 passed***
- [x] **SA-17 (issue #68)** Maintenance côté console : remontée signée
  `maintenance` (jeton chiffré Fernet via `PHARMACIE_CONSOLE_WRAP` /
  `CONSOLE_SECRET`), table console `acces_maintenance` (schéma **v9**),
  `GET /api/officines/{id_public}/maintenance/sante` pour l'opérateur (callback
  `CONSOLE_URL_OFFICINE`), journaux `maintenance_ouverte` / `maintenance_fermee`
  — *vérif : `tests/test_maintenance_console.py` (2), console **69 passed**,
  racine **517 passed***
- [x] **SA-18 (issue #69)** Consentement explicite du pharmacien
- [x] **SA-19 (issue #70)** Plusieurs officines, sans passe-droit —
  *vérif : `tests/test_multi_officines.py` (6)*
- [x] **E78 — SA-20 (issue #71) Suspension et expiration effectives** :
  `serveur/core/licence.py` applique la règle de vente (statut `active`,
  expiration Porto-Novo, grâce de 14 jours après la dernière confirmation) et
  produit le bandeau des 7 derniers jours ; un refus **403** en français
  intervient avant toute transaction, sans écrire vente, stock ni journal ;
  lecture, sauvegarde et connexion restent ouvertes. Console : boutons
  « Suspendre » / « Rétablir » avec motif obligatoire et journal
  `licence_suspendue` / `licence_retablie` ; la réponse signée porte le bloc
  `licence`, que l'officine applique à chaque échange — une licence suspendue
  ou expirée continue donc d'envoyer pour recevoir son rétablissement. Message
  de connexion refusée distingué d'une session expirée — *vérif :
  `tests/test_licence_effective.py` (14 tests),
  `console/tests/test_licence_effective_console.py` (5 tests) et 2 tests
  d'intégration dans `tests/test_remontee_envoi.py`, console **69 passed**,
  racine **477 passed***
- [x] **SA-21 (issue #72)** Opérateurs Super admin — `POST /api/auth/operateurs`,
  `POST /api/auth/operateurs/{id}/desactivation`, journal `creation_operateur` /
  `desactivation_operateur`, protection du dernier actif ; tests
  `console/tests/test_operateurs.py` (SA-21) + `tests/test_operateurs_console_sa21.py`
  (ROLES inchangés, jeton console refusé sur `GET /api/officine`). Racine **531**,
  console **73**.

## Terminal — parité des modules (2026-11-11)

- [x] **E64 — Commandes, ventes et comptes dans le terminal** : écran
  **Commandes** (suggestions → brouillon → envoyée → réception avec lot et
  péremption par ligne), écran **Ventes** (historique, détail, annulation avec
  avoir), écran **Comptes** (comptes, rôles, modules, opérations, activation,
  mots de passe) ; raccourcis **8 / 9 / 0**, filtrage par modules, confirmation
  avant action destructrice — *vérif : `tests/test_ecrans_tui.py` (5 tests
  supplémentaires : montage des écrans, réception, caissier sans `gerer_acces`,
  raccourcis, création d'un brouillon)*

- [x] **E69 — Caisse : quantité restante et prix toujours visibles** : largeurs
  fixes Code / Nom / Stock / Prix, nom tronqué avec « … » et ligne de détail
  (nom complet, stock, prix, seuil) sous le tableau ; paliers adaptatifs
  **120 / 100 / 88** colonnes, Code masqué sous 88 ; `on_resize` recalcule le
  palier. Même principe sur **Stock** et **Produits** — *vérif :
  `tests/test_texte_terminal.py` (4 tests de troncature) et
  `tests/test_ecrans_tui.py` (largeurs à 120 / 100 / 88, nom long, détail),
  captures SVG à 100 et 88 colonnes, suite complète **423 passed***
