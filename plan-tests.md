# Plan de tests — Pharmacie 360

> Compagnon de `plan-pharmacie.md`. Chaque test porte un identifiant unique
> (ex. STO-04). Une tâche n'est **finie** que lorsque ses tests sont cochés.
> Les cases se cochent dans `suivi-progression.md` (le suivi global) et ici.

---

## 1. Stratégie

| Principe | Détail |
|---|---|
| Un test = une preuve | Chaque comportement important a un test qui le prouve |
| Isolation totale | Les tests s'exécutent sur une **base temporaire** créée pour l'occasion (fixture `conn` de `tests/conftest.py`) — jamais sur les données réelles |
| Automatique d'abord | Tout ce qui est logique (`core/`) et API est testé par **pytest** |
| Manuel ensuite | Les interfaces (terminal, web, réseau) sont vérifiées par des scénarios manuels listés ici |
| Un test rouge = tout s'arrête | On ne code jamais par-dessus un test qui échoue |
| Test d'abord (si possible) | On écrit le test AVANT la fonction, pour prouver qu'il échoue puis qu'il passe |

### Commandes (depuis la racine du projet)

```bash
pytest                          # tous les tests
pytest tests/test_stock.py -v   # un seul fichier, détail par test
pytest -k "vente"               # uniquement les tests dont le nom contient "vente"
pytest --maxfail=1              # s'arrêter à la première erreur
```

### Environnement de test
- `tests/conftest.py` fournit : une base SQLite temporaire initialisée, un compte
  pharmacien, un compte vendeur, un médicament de démonstration.
- `pyproject.toml` configure pytest pour que `serveur` soit importable.
- Les tests de l'API utilisent `TestClient` (FastAPI) : le serveur tourne en mémoire,
  aucun port réseau nécessaire.

---

## 2. Inventaire des tests

Légende : ✅ vert = test qui passe · ⬜ à écrire · ❌ rouge = échec à corriger.
Colonne "Vérifié" à cocher quand le test est écrit ET passe.

### SEC — sécurité (`tests/test_securite.py`, phase 1)

| ID | Test (fonction pytest) | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| SEC-01 | `test_creation_et_hachage` | le mot de passe n'est jamais en clair dans la base | la colonne `mot_de_passe_hash` ne contient pas le mot de passe | ✅ |
| SEC-02 | `test_verification_mot_de_passe` | la comparaison bon/mauvais mot de passe | bon → `True`, mauvais → `False` | ✅ |
| SEC-03 | `test_authentification_reussie` | la connexion avec les bons identifiants | renvoie id, nom et rôle | ✅ |
| SEC-04 | `test_authentification_inconnu` | connexion avec un utilisateur inexistant | `ErreurAuthentification` | ✅ |
| SEC-05 | `test_authentification_mauvais_mot_de_passe` | même message d'erreur que SEC-04 (ne révèle pas si le compte existe) | `ErreurAuthentification`, même texte | ✅ |
| SEC-06 | `test_mot_de_passe_trop_court` | refus d'un mot de passe < 8 caractères | `ValueError` avec message clair | ✅ |
| SEC-07 | `test_role_invalide` | refus d'un rôle autre que pharmacien/vendeur | `ValueError` | ✅ |
| SEC-08 | `test_nom_utilisateur_duplique` | refus d'un nom déjà pris | `ValueError` | ✅ |
| SEC-09 | `test_jeton_creation_decodage` | un jeton valide se décode | contient le bon id et le bon rôle | ✅ |
| SEC-10 | `test_jeton_modifie` | un jeton altéré est refusé | `ErreurAuthentification` | ✅ |

#### SEC — sessions révocables (`tests/test_sessions.py`, chantier C, issue #13)

| ID | Test (fonction pytest) | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| SEC-11 | `test_jetons_portent_des_jti_uniques` | chaque jeton porte un `jti` unique | deux jetons = deux `jti` différents | ✅ |
| SEC-12 | `test_ouvrir_session_cree_la_ligne` | la connexion ouvre une ligne `sessions` | ligne avec le bon `utilisateur_id`, `expire_le` ≈ maintenant + 12 h, `revoquee_le` vide | ✅ |
| SEC-13 | `test_valider_session_rafraichit_lactivite` | chaque requête met à jour `derniere_activite` | la valeur change | ✅ |
| SEC-14 | `test_session_revoquee_refusee` | une session révoquée (déconnexion) est refusée | `ErreurAuthentification` « révoquée » | ✅ |
| SEC-15 | `test_session_expiree_refusee` | une session dont l'échéance est passée est refusée | `ErreurAuthentification` « expirée » | ✅ |
| SEC-16 | `test_session_inactive_refusee` | une session inactive au-delà du délai est refusée (contrôle serveur) | `ErreurAuthentification` « expirée » | ✅ |
| SEC-17 | `test_session_recemment_active_acceptee` | une activité récente est acceptée | aucune erreur | ✅ |
| SEC-18 | `test_session_inconnue_refusee` | un `jti` inconnu est refusé | `ErreurAuthentification` « inconnue » | ✅ |
| SEC-19 | `test_revoquer_sessions_toutes_les_sessions_du_compte` | la révocation ferme toutes les sessions du compte, pas celles des autres | 2 révoquées, 1 intacte | ✅ |
| SEC-20 | `test_revoquer_sessions_expirees_uniquement` | à la connexion, seules les sessions déjà expirées sont clôturées | 1 clôturée, 1 intacte | ✅ |
| SEC-21 | `test_changement_mot_de_passe_revoque_les_sessions` | changer son mot de passe révoque toutes ses sessions | session refusée, nouveau mot de passe accepté | ✅ |
| SEC-22 | `test_reinitialisation_mot_de_passe_revoque_les_sessions` | la réinitialisation révoque aussi les sessions | session refusée | ✅ |
| SEC-23 | `test_desactivation_revoque_les_sessions` | désactiver un compte révoque ses sessions | session refusée | ✅ |
| SEC-24 | `test_jeton_sans_jti_refuse` | un jeton émis avant la table `sessions` (sans `jti`) est refusé | `ErreurAuthentification` | ✅ |

### STO — stock (`tests/test_stock.py`, phase 1)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| STO-01 | `test_ajout_et_obtention` | ajouter puis relire un médicament | tous les champs sont corrects (dont prix en unités mineures) | ✅ |
| STO-02 | `test_code_duplique` | refus d'un code déjà utilisé | `ErreurStock` | ✅ |
| STO-03 | `test_validation_champs_invalides` | prix négatif, stock négatif, code vide, nom vide | `ErreurStock` à chaque fois | ✅ |
| STO-04 | `test_modification` | modifier prix et stock puis relire | nouvelles valeurs + `modifie_le` mis à jour | ✅ |
| STO-05 | `test_modification_inconnu` | modifier un identifiant inexistant | `MedicamentIntrouvable` | ✅ |
| STO-06 | `test_suppression` | supprimer puis relire | `MedicamentIntrouvable` | ✅ |
| STO-07 | `test_suppression_avec_ventes` | supprimer un médicament déjà vendu | `ErreurStock` (l'historique est protégé) | ✅ |
| STO-08 | `test_recherche` | recherche par nom ou par code | seuls les résultats pertinents reviennent | ✅ |
| STO-09 | `test_alertes` | stock ≤ seuil → dans les alertes, sinon absent | liste exacte | ✅ |
| STO-10 | `test_reapprovisionnement` | ajouter du stock | stock augmenté + entrée au journal | ✅ |
| STO-11 | `test_journal_actions` | ajout/modification/suppression | une entrée d'audit par action | ✅ |
| STO-12 | `test_liste_triee_par_nom` | ordre alphabétique insensible à la casse | liste triée par nom | ✅ |

### VEN — ventes (`tests/test_ventes.py`, phase 1)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| VEN-01 | `test_vente_simple` | une vente de plusieurs articles | total exact en unités mineures, stock décrémenté | ✅ |
| VEN-02 | `test_panier_vide` | refus d'une vente sans articles | `ErreurVente` | ✅ |
| VEN-03 | `test_quantite_invalide` | quantité 0 ou négative | `ErreurVente` | ✅ |
| VEN-04 | `test_stock_insuffisant_annule_tout` | stock manquant au milieu du panier | `ErreurVente` ET **rien n'est modifié** (stock intact, aucune vente créée) | ✅ |
| VEN-05 | `test_lignes_dupliquees_agregees` | deux lignes pour le même article (5 + 3, stock 6) | `ErreurVente` : le stock ne devient jamais négatif | ✅ |
| VEN-06 | `test_medicament_inconnu` | vendre un article inexistant | `ErreurVente` | ✅ |
| VEN-07 | `test_historique` | liste des ventes | la plus récente d'abord, avec le nom du vendeur | ✅ |
| VEN-08 | `test_obtention_vente_avec_lignes` | détail d'une vente | lignes complètes (nom, quantité, prix unitaire) | ✅ |
| VEN-09 | `test_statistiques` | compteurs et total du jour | chiffres exacts | ✅ |
| VEN-10 | `test_vente_journalisee` | chaque vente est tracée | entrée "vente" au journal | ✅ |

### API — routes (`tests/test_api.py`, phase 2)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| API-01 | `test_sante` | la route de santé + profil monnaie | `GET /api/sante` → 200 avec `{"etat": "ok", "monnaie": {"code", "symbole", "divisions"}}` | ✅ |
| API-02 | `test_acces_sans_jeton` | accès sans connexion | 401 | ✅ |
| API-03 | `test_connexion_valide` | connexion avec bons identifiants | 200 + jeton + rôle | ✅ |
| API-04 | `test_connexion_mauvais_mot_de_passe` | connexion avec mauvais mot de passe | 401, message neutre | ✅ |
| API-05 | `test_creation_compte_par_pharmacien` | créer un compte | 201 | ✅ |
| API-06 | `test_creation_compte_par_vendeur` | un vendeur tente de créer un compte | 403 | ✅ |
| API-07 | `test_creation_compte_duplique` | nom d'utilisateur déjà pris | 409 | ✅ |
| API-08 | `test_ajout_medicament_par_pharmacien` | ajouter un médicament | 201 | ✅ |
| API-09 | `test_ajout_medicament_par_vendeur` | un vendeur tente d'ajouter | 403 | ✅ |
| API-10 | `test_modification_medicament` | modifier un champ | 200, valeur changée | ✅ |
| API-11 | `test_suppression_medicament` | supprimer | 204 puis introuvable | ✅ |
| API-12 | `test_validation_entrees` | quantité 0, stock négatif, rôle bidon | 422 (refus avant d'entrer dans la logique) | ✅ |
| API-13 | `test_vente_complete` | pharmacien crée l'article, vendeur vend | 201, total correct, stock décrémenté | ✅ |
| API-14 | `test_vente_stock_insuffisant` | vente au-delà du stock | 400 | ✅ |
| API-15 | `test_historique_ventes_reserve_pharmacien` | accès à l'historique | vendeur → 403, pharmacien → 200 | ✅ |
| API-16 | `test_alertes_endpoint` | article sous le seuil | présent dans `GET /api/alertes` | ✅ |
| API-17 | `test_stats_endpoint` | chiffres du tableau de bord | cohérents avec la base | ✅ |
| API-18 | `test_deconnexion_revoque_le_jeton` | la déconnexion révoque le jeton côté serveur | 200 puis 401 « révoquée », ligne `sessions` datée | ✅ |
| API-19 | `test_changement_mot_de_passe_revoque_toutes_les_sessions` | changer son mot de passe révoque toutes les sessions du compte | les deux jetons → 401, reconnexion avec le nouveau mot de passe | ✅ |
| API-20 | `test_desactivation_revoque_les_sessions` | désactiver un compte révoque ses sessions | jeton du compte désactivé → 401 | ✅ |
| API-21 | `test_inactivite_refusee_par_le_serveur` | l'inactivité est jugée par le serveur | `derniere_activite` dépassée → 401 « expirée » | ✅ |
| API-22 | `test_chaque_requete_rafraichit_derniere_activite` | chaque requête rafraîchit `derniere_activite` | la valeur change | ✅ |
| API-23 | `test_connexion_cree_et_nettoie_les_sessions` | la connexion crée une ligne par jeton et clôture les expirées | 3 lignes, l'expirée clôturée, l'ancien jeton expiré → 401 | ✅ |
| API-24 | `test_reception_deux_lots_meme_produit` | deux lignes de réception du même produit (chantier J) | deux lots distincts, stock = somme, une entrée de journal par lot | ✅ |
| API-25 | `test_reception_quantite_negative_ou_nulle_refusee` | un lot à quantité 0 est refusé | 422, rien n'entre en stock (tout ou rien) | ✅ |
| API-26 | `test_medicaments_renvoie_fournisseur_id_et_nom` | `GET /api/medicaments` renvoie le fournisseur | `fournisseur_id` et `fournisseur_nom` corrects | ✅ |
| API-27 | `test_medicament_sans_fournisseur_fournisseur_nom_vide` | un article sans fournisseur | `fournisseur_nom` vide, aucune erreur | ✅ |
| API-28 | `test_terminal_deux_entrees_creent_deux_lots` | deux entrées successives du terminal | deux lots distincts, stock = somme | ✅ |
| API-29 | `test_api_vente_stupefiant_grille_incomplete_refusee` (chantier F) | vente de stupéfiant avec un champ de grille vide | 400 message français, stock inchangé | ✅ |
| API-30 | `test_api_vente_stupefiant_complete_et_consultation` (chantier F) | vente complète + consultation du registre | 201, ligne de registre complète (n°, spécialité, liste, lot, auteur) | ✅ |
| API-31 | `test_api_registre_reserve_a_la_permission` (chantier F) | consultation du registre | 401 sans jeton, 403 sans « gerer_produits_controles » (caissier inclus) | ✅ |
| API-32 | `test_api_vente_stupefiant_par_caissier_refusee` (chantier F) | caissier contourne l'écran | 403, même avec une grille complète | ✅ |
| API-33 | `test_api_liste_invalide_refusee` (chantier F) | classification produit hors (vide, 1, 2, stupéfiants) | 400 message français | ✅ |
| API-34 | `test_entree_achat_1000_vente_vide_calcule_le_public` (chantier K) | entrée achat 1000, PP vide | produit et lot à 1000, vente 1310, stock +, journal avant/après prix | ✅ |
| API-35 | `test_entree_achat_1000_vente_1500_conserve_le_public_saisi` (chantier K) | entrée achat 1000, PP 1500 | vente 1500 conservée exactement | ✅ |
| API-36 | `test_entree_prix_public_seul_est_conserve_sans_toucher_l_achat` (chantier K) | PP seul saisi | vente changée, achat du produit inchangé | ✅ |
| API-37 | `test_entree_sans_prix_ne_touche_ni_aux_prix_ni_au_lot_existant` (chantier K) | entrée sans prix | stock +, prix inchangés, prix du lot non écrasé | ✅ |
| API-38 | `test_reception_avec_prix_sur_la_ligne` (chantier K) | réception avec prix sur la ligne | mêmes effets que l'entrée directe | ✅ |
| API-39 | `test_reception_prix_public_seule_par_un_compte_sans_voir_prix_achat` (chantier K) | PP toujours saisissable à la réception | PP appliqué, achat envoyé ignoré, pas de bloc « fiscal » | ✅ |
| API-40 | `test_entree_sans_voir_prix_achat_ignore_l_achat_et_le_ht` (chantier K) | entrée sans « voir_prix_achat » | entrée réussit, achat et HT ignorés, PP appliqué | ✅ |
| API-41 | `test_reception_ht_21902_aib_1_pourcent_avec_ifu` (chantier K) | HT 21902, fournisseur IFU actif | AIB 219 (1 %), TVA 3942 (18 %), TTC 25844, enregistrés en base | ✅ |
| API-42 | `test_fournisseur_sans_ifu_aib_5_pourcent` (chantier K) | même HT, IFU désactivé | AIB 1095 (5 %) | ✅ |
| API-43 | `test_aib_parametrable_par_configuration` (chantier K) | taux AIB changé dans la config | nouveau taux appliqué sans toucher la logique | ✅ |
| API-44 | `test_entree_ht_calcule_si_non_saisi` (chantier K) | HT vide à l'entrée | HT = quantité × achat appliqué, AIB et TVA suivent | ✅ |
| API-45 | `test_produit_exonere_tva_zero_aib_toujours_calcule` (chantier K) | produit tva_taux = -1 | TVA 0, AIB toujours calculé sur le HT | ✅ |
| API-46 | `test_prix_negatifs_ou_montant_ht_invalide_refuses` (chantier K) | prix ou HT négatifs | 422, rien ne bouge | ✅ |
| API-47 | `test_profil_fiscalite_expose_les_taux` (chantier K) | /api/sante | taux fiscaux exposés (TVA 18 %, AIB 1/5 %) | ✅ |

### REG — Registre officiel des stupéfiants (issue #16, chantier F, tests **automatiques**)

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| REG-01 | `test_vente_stupefiant_sans_un_champ_refusee_et_stock_intact` (8 champs) | vente de stupéfiant sans un seul champ de la grille | refus (message français), stock inchangé, aucune ligne | ✅ |
| REG-02 | `test_vente_complete_ecrit_une_ligne_complete` | vente complète | ligne avec toutes les recopies (spécialité, DCI, forme, dosage, liste, quantité, prix entier, lot_id/numero_lot/péremption, auteur id+nom, date = date de la vente) | ✅ |
| REG-03 | `test_update_et_delete_interdits_sur_le_registre` | UPDATE (y compris vers NULL) et DELETE en SQL direct | échec « append-only », ligne intacte | ✅ |
| REG-04 | `test_renommage_produit_apres_vente_laisse_la_ligne_identique` | renommer le produit après la vente | ligne du registre identique | ✅ |
| REG-05 | `test_suppression_compte_auteur_conserve_le_nom_recopie` | supprimer vente, lot, produit et compte auteur | ligne identique, nom recopié conservé | ✅ |
| REG-06 | `test_annulation_ajoute_une_seconde_ligne_sans_modifier_la_premiere` | annuler la vente | seconde ligne liée (quantité rendue), première intacte, stock revenu | ✅ |
| REG-07 | `test_deux_ventes_ne_recoivent_pas_le_meme_numero` | deux ventes | numéros de registre 1 et 2, jamais réutilisés | ✅ |
| REG-08 | `test_migration_controle_vers_liste` | base existante avec `controle` | 1 → « stupéfiants », 0 → liste vide, colonne retirée | ✅ |
| REG-09 | `test_vente_stupefiant_sur_deux_lots_ecrit_deux_lignes` | une ligne vendue sur deux lots | une ligne de registre par lot (identité recopiée) | ✅ |

### ANA — Analyses et exports des ventes (issue #8, tests **automatiques**)

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| ANA-01 | `test_analyser_ventes_totaux` | deux ventes, deux vendeurs | totaux exacts (nb, total, marge, quantités) | ✅ |
| ANA-02 | `test_analyser_ventes_filtre_periode` | bornes inclusives, début seul, fin seule | seule la vente attendue remonte | ✅ |
| ANA-03 | `test_analyser_ventes_filtre_produit` | filtre par médicament | vente et totaux du produit, regroupement | ✅ |
| ANA-04 | `test_analyser_ventes_filtre_client` | filtre par client | seule la vente du client remonte | ✅ |
| ANA-05 | `test_analyser_ventes_filtre_mode_paiement` | filtre par mode | vente + regroupement du mode | ✅ |
| ANA-06 | `test_analyser_ventes_filtre_operateur` | filtre par opérateur | vente + regroupement de l'opérateur | ✅ |
| ANA-07 | `test_analyser_ventes_annulees_hors_des_totaux` | vente annulée | visible et marquée, exclue des totaux | ✅ |
| ANA-08 | `test_analyser_ventes_regroupements` | paiements, jours, produits, opérateurs | chiffres exacts par groupe | ✅ |
| ANA-09 | `test_analyser_ventes_filtres_invalides` | dates fausses, ordre, mode inconnu, booléen | `ErreurAnalyse` en français | ✅ |
| ANA-10 | `test_exporter_ventes_csv` | CSV enrichi | colonnes, téléphone client, articles, montants entiers | ✅ |
| ANA-11 | `test_exporter_ventes_csv_respecte_les_filtres` | CSV avec filtres | seules les ventes filtrées exportées | ✅ |
| ANA-12 | `test_api_analyses_ventes` | `GET /api/analyses/ventes` + filtres | 200, totaux exacts, filtre invalide → 400 | ✅ |
| ANA-13 | `test_api_export_ventes_enrichi` | `GET /api/export/ventes` | CSV enrichi, filtres appliqués | ✅ |
| ANA-14 | `test_api_analyses_reservees_au_module` | accès analyse + export | vendeur → 403, pharmacien → 200 | ✅ |
| ANA-15 | `test_analyser_ventes_filtre_produit_panier_mixte` | panier mélangé filtré sur un produit | totaux/regroupements limités aux lignes du produit | ✅ |
| ANA-16 | `test_exporter_ventes_csv_protege_les_formules` | noms commençant par =, +, -, @ | cellules préfixées d'une apostrophe | ✅ |
| ANA-17 | `test_exporter_ventes_csv_refuse_au_dela_de_la_limite` | plus de 10 000 ventes | `ErreurAnalyse` « Export refusé » (pas de coupure) | ✅ |
| ANA-18 | `test_api_export_ventes_refuse_trop_de_ventes` | export volumineux via l'API | 400 avec le message « Export refusé » | ✅ |

### AUT — Autorisations explicites par rôle (issue #11, tests **automatiques**)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| AUT-01 | `test_colonnes_explicites_a_zero_a_la_creation` | les colonnes `modules_explicites` / `permissions_explicites` | 0 = préréglage du rôle à la création | ✅ |
| AUT-02 | `test_liste_vide_explicite_aucune_operation` | enregistrer une liste vide | 1 + liste vide = aucune opération (plus de préréglage) | ✅ |
| AUT-03 | `test_preset_pharmacien_complet` | préréglage du pharmacien | tous les modules et permissions par défaut | ✅ |
| AUT-04 | `test_preset_assistant_sans_produits_controles` | préréglage de l'assistant | plus de `gerer_produits_controles` (case à cocher) | ✅ |
| AUT-05 | `test_permissions_administration_fusionnees` | permissions `creer_compte` / `reinitialiser_mot_de_passe` | supprimées, `ValueError` si demandées | ✅ |
| AUT-06 | `test_retrait_gerer_acces_refuse_au_dernier_gestionnaire` | retirer `gerer_acces` au dernier pharmacien actif | `ValueError`, rien n'est modifié | ✅ |
| AUT-07 | `test_desactivation_dernier_pharmacien_refusee` | désactiver le dernier pharmacien actif | `ValueError` | ✅ |
| AUT-08 | `test_desactivation_seul_gestionnaire_refusee` | désactiver le seul gestionnaire (un autre pharmacien actif existe) | `ValueError` (pas de verrouillage) | ✅ |
| AUT-09 | `test_pas_de_protection_pour_les_autres_roles` | la protection ne concerne que le pharmacien | vendeur désactivable, permissions librement modifiées | ✅ |
| AUT-10 | `test_connexion_renvoie_modules_et_permissions` | réponse de connexion | modules ET permissions résolues | ✅ |
| AUT-11 | `test_cases_appliquees_au_pharmacien` | décocher des cases au pharmacien | opération/module refusés (403) | ✅ |
| AUT-12 | `test_vente_sans_module_caisse_refusee_meme_pharmacien` | coche « caisse » décochée au pharmacien | vente 403 | ✅ |
| AUT-13 | `test_produit_controle_sans_permission_refuse_meme_pharmacien` | coche « contrôlés » décochée au pharmacien | vente contrôlée 403 | ✅ |
| AUT-14 | `test_statut_commande_sans_permission_refuse_meme_pharmacien` | envoi de commande sans la coche | 403, même pharmacien | ✅ |
| AUT-15 | `test_gestion_comptes_uniquement_gerer_acces` | création, modules, permissions, activation, mot de passe | 403 sans `gerer_acces`, OK avec (tous les rôles) | ✅ |
| AUT-16 | `test_dernier_pharmacien_protege_via_api` | retrait `gerer_acces` et désactivation via l'API | 400 avec message clair | ✅ |
| AUT-17 | `test_migration_base_existante_conserve_le_preset` | base existante (ancien schéma) | colonnes ajoutées à 0 = préréglage, comptes et droits conservés | ✅ |

### HOR — Horloge unique Africa/Porto-Novo (issue #14, chantier D)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| HOR-01 | `test_heure_porto_novo_decale_une_heure` | la conversion UTC → heure locale | 00 h 30 UTC = 01 h 30 locale (UTC+1) | ✅ |
| HOR-02 | `test_heure_porto_novo_sans_fuseau_lu_comme_utc` | un datetime sans fuseau | lu comme UTC (convention des dates stockées) | ✅ |
| HOR-03 | `test_annee_porto_novo_bascule_a_minuit_locale` | le basculement d'année | 31 déc. 23 h 30 UTC → année 2026 | ✅ |
| HOR-04 | `test_date_porto_novo_bascule_a_minuit_locale` | le basculement de jour | 31 déc. 23 h 30 UTC → 1er janv. | ✅ |
| HOR-05 | `test_modificateur_jour_local` | la conversion SQLite d'un jour UTC | date('23:30', modificateur) = lendemain | ✅ |
| HOR-06 | `test_heure_porto_novo_par_defaut_present` | l'appel sans argument | heure présente, avec fuseau | ✅ |

### AVO — Facture interne et avoirs (issue #14, chantier D)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| AVO-01 | `test_facture_suit_l_annee_de_l_horloge` | l'année du numéro de facture | F-2025-…-001 puis F-2026-…-001 (séquence par année) | ✅ |
| AVO-02 | `test_annulation_cree_avoir_lie_a_la_facture` | l'avoir à l'annulation | A-AAAA-NNNNNNNNN lié à la facture, visible au détail | ✅ |
| AVO-03 | `test_avoir_ne_reutilise_pas_le_numero_de_facture` | numéro jamais réutilisé | avoir ≠ numéro de facture, suite des factures intacte | ✅ |
| AVO-04 | `test_avoirs_sequentiels_par_annee` | la séquence des avoirs | …-000000001 puis …-000000002 | ✅ |
| AVO-05 | `test_un_seul_avoir_par_facture` | double annulation refusée | une seule ligne d'avoir par facture | ✅ |
| AVO-06 | `test_annulation_sans_facture_reste_possible` | vente ancienne sans facture | annulation OK, sans avoir | ✅ |
| AVO-07 | `test_prochain_numero_avoir_format` | le compteur d'avoirs | A-2026-…-001, puis 002, puis A-2027-…-001 | ✅ |

### BDD — Connexion SQLite (issue #14, chantier D)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| BDD-01 | `test_connexion_attend_5_secondes_si_verrouillee` | l'option de connexion | `sqlite3.connect(..., timeout=5)` | ✅ |
| BDD-02 | `test_migration_cree_la_table_des_avoirs` | base d'avant le chantier D | table `avoirs` créée au démarrage, sans perte | ✅ |

### VEN — ventes (complément chantier D : jour de caisse)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| VEN-11 | `test_statistiques_jour_de_l_horloge` | le « jour » des statistiques | suit l'horloge locale, pas l'UTC | ✅ |
| VEN-12 | `test_vente_de_23h30_utc_compte_pour_le_lendemain_local` | le scénario de l'issue (23 h UTC) | la vente compte pour le lendemain local, pas la veille | ✅ |
| VEN-13 | `test_rapport_caisse_jour_de_l_horloge` | le « jour » du rapport de caisse | suit l'horloge locale, pas l'UTC | ✅ |

### JOU / TVA / VEN — chantier G (issue #17, tests **automatiques**)

#### JOU — journal figé (`tests/test_journal_compte_supprime.py`)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| JOU-01 | `test_colonne_utilisateur_nom_existe` | la colonne du nom figé | présente sur la table journal | ✅ |
| JOU-02 | `test_journal_sans_cle_etrangere_sur_utilisateur_id` | le schéma du journal | plus de REFERENCES utilisateurs | ✅ |
| JOU-03 | `test_update_utilisateur_id_vers_null_refuse` | l'UPDATE vers NULL | refusé par le trigger append-only | ✅ |
| JOU-04 | `test_update_utilisateur_id_vers_un_autre_refuse` | l'UPDATE vers un autre identifiant | refusé | ✅ |
| JOU-05 | `test_update_utilisateur_nom_refuse` | l'UPDATE du nom figé | refusé | ✅ |
| JOU-06 | `test_suppression_compte_conserve_identifiant_et_nom` | la suppression du compte auteur | la ligne d'audit reste identique (id + nom figés), le filtre par auteur la retrouve | ✅ |
| JOU-07 | `test_ligne_systeme_sans_auteur` | une entrée du système (id NULL) | affichée « — » | ✅ |
| JOU-08 | `test_migration_reconstruit_le_journal_sans_fk` | une ancienne base (FK ON DELETE SET NULL) | table reconstruite sans FK, noms recopiés, suppression du compte sans effet | ✅ |

#### TVA — sémantique du taux (`tests/test_tva_exoneree_et_vente_sans_prix.py` + API)

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| TVA-01 | `test_taux_ligne_exonere_et_taux_explicites` | le taux effectif | -1 → 0 ; 18 → 0,18 ; 5 → 0,05 ; 0 jamais taxé | ✅ |
| TVA-02 | `test_defaut_medicament_neuf_exonere` | le défaut d'un produit neuf | `tva_taux = -1` | ✅ |
| TVA-03 | `test_taux_zero_refuse_avec_message_clair` | la saisie de 0 | refusée (message français) | ✅ |
| TVA-04 | `test_facture_exoneree_sans_tva` | une vente exonérée | TVA 0, HT = TTC | ✅ |
| TVA-05 | `test_facture_taxe_uniquement_le_taux_explicite` | un taux explicite (18) | TVA calculée au taux saisi | ✅ |
| TVA-06 | `test_migration_produits_zero_vers_exoneres` | une ancienne base (0) | produit → -1 ; ligne figée → 18 ; chiffres de l'ancienne facture inchangés | ✅ |
| TVA-07 | `test_tva_par_produit` (API) | défaut, -1, 18, 5 et refus de 0 | défaut et -1 exonérés ; 18 et 5 taxés ; 0 → 400 | ✅ |
| TVA-08 | `test_facture_fiscale_ht_tva_marge` (API) | la facture avec taux explicite 18 | HT / TVA / marge exacts | ✅ |

#### VEN — vente sans prix

| ID | Test | Ce qui est vérifié | Résultat attendu | Vérifié |
|---|---|---|---|---|
| VEN-14 | `test_vente_sans_prix_refusee` | une vente dont `prix_vente_min = 0` | refusée avant toute écriture (vente, stock, audit) | ✅ |
| VEN-15 | `test_vente_panier_mixte_sans_prix_rien_n_est_ecrit` | un panier avec une ligne à 0 | toute la vente refusée, stock intact | ✅ |
| VEN-16 | `test_vente_sans_prix_refusee_api` (API) | la route de vente | 400 avec message en français | ✅ |

### TUI — client terminal (phase 3, tests **manuels** sur le PC)

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| TUI-01 | L'application démarre sans erreur | `python -m client_terminal` ne produit aucune erreur | ✅ |
| TUI-02 | La connexion fonctionne | bon compte → écran d'accueil ; mauvais → message clair | ✅ |
| TUI-03 | Le stock s'affiche en tableau | colonnes lisibles : code, nom, stock, prix | ✅ |
| TUI-04 | La recherche filtre | taper "para" ne montre que les correspondances | ✅ |
| TUI-05 | Tout est faisable à la souris ET au clavier | chaque action a un bouton cliquable + un raccourci | ✅ |
| TUI-06 | Une vente complète fonctionne | panier → encaissement → le stock affiché diminue | ✅ |
| TUI-07 | L'interface ne se fige jamais | pendant un appel réseau lent, l'écran reste réactif (vérifié automatiquement : réponse 0,4 s pendant un appel de 2 s) | ✅ |
| TUI-08 | Cohérence avec le web | une vente au terminal est visible sur le web (et inversement) | ✅ |
| TUI-09 | `test_terminal_entree_vide_lot_pour_le_lot_suivant` (chantier J) | après une entrée, lot/péremption se vident (le lot suivant du même article se saisit sans re-soumettre le précédent) | champs vidés, sélection et quantité conservées | ✅ |
| TUI-10 | `test_ecran_vente_exige_la_grille_pour_un_stupefiant` (chantier F) | encaisser un panier avec un stupéfiant | la grille officielle s'ouvre, la vente part avec l'ordonnance complète | ✅ |
| TUI-11 | `test_ecran_vente_sans_stupefiant_encaisse_directement` (chantier F) | panier ordinaire | pas de grille, la vente part immédiatement | ✅ |
| TUI-12 | `test_terminal_envoie_les_prix_saisis` (chantier K) | entrée au terminal avec achat, PP et HT | un seul appel avec les trois prix | ✅ |
| TUI-13 | `test_terminal_masque_achat_et_ht_sans_voir_prix_achat` (chantier K) | compte sans « voir_prix_achat » | champs achat/HT absents, PP toujours là | ✅ |

### WEB — client web (phase 4, tests **manuels**) — vérifiés dans un vrai navigateur (Firefox headless 360 px, `scripts/verifier_web.py`) ; à reconfirmer au doigt sur ton téléphone

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| WEB-01 | La page se charge sur le téléphone | même Wi-Fi, ouvrir `http://<IP-du-PC>:8000` | ✅ |
| WEB-02 | Connexion au doigt | champs tactiles, clavier adapté | ✅ |
| WEB-03 | Tableau de bord | alertes, ventes du jour, total du jour corrects | ✅ |
| WEB-04 | Stock + recherche | la liste défile bien, la recherche filtre | ✅ |
| WEB-05 | Caisse tactile | une vente complète se fait au doigt | ✅ |
| WEB-06 | Mise en page étroite | aucun défilement horizontal, boutons larges | ✅ |
| WEB-07 | Temps réel | une vente faite au terminal apparaît sur le web sans recharger la page | ✅ |
| WEB-08 | Session côté serveur (chantier C) | le jeton est dans `sessionStorage` (pas `localStorage`) ; la déconnexion révoque la session ; un onglet rouvert redemande la connexion ; un jeton révoqué répond 401 | ✅ |
| WEB-09 | Réception multi-lots (chantier J) | CSV à deux lignes du même code → deux lignes de lot ; « + Ajouter un lot » ; total reçu comparé au commandé (⚠ si différent) ; validation → un lot par ligne dans la base temporaire | ✅ |
| WEB-10 | Entrées/réception avec prix et AIB (chantier K) | aux entrées et à la réception : PP toujours saisissable, achat/HT seulement avec « voir_prix_achat » ; la validation (un clic) affiche HT/TVA/AIB/TTC ; la fiche fournisseur porte la case « IFU actif » | ✅ |
| WEB-11 | Formulaires réception/entrées aérés (chantier O) | libellés visibles au-dessus de chaque champ (Quantité, N° de lot, Péremption, Achat, Prix public, Montant HT), champs larges et espacés (≥ 0,5 rem), un bloc bordé par lot reçu, « + Ajouter un lot » bien visible, total reçu/commandé en gras ; à 360 px aucun défilement horizontal ; captures avant/après `captures/chantier-o-*.png` | ✅ |

### IA — assistant (phase 5)

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| IA-01 | L'interface `Assistant` est branchée sans toucher à `core/` ni aux écrans | revue du code : seul `services/` est concerné | ✅ |
| IA-02 | Ollama répond | test avec un modèle factice (mock) puis un vrai modèle local | ⬜ 📌 installation Ollama reportée (décision utilisateur 2026-11-04) — mock déjà testé |
| IA-03 | Aucune donnée sensible n'est envoyée | vérifier ce que reçoit le modèle : ni prix, ni données personnelles | ✅ |
| IA-04 | Le chat fonctionne dans le terminal | poser une question depuis l'écran assistant | ✅ |
| IA-05 | Le chat fonctionne sur le web | poser une question depuis le téléphone | ✅ |
| IA-06 | Le modèle est remplaçable | changer Ollama → cloud en modifiant un seul fichier (revue) | ✅ |

### SYS — mise en service (phase 6)

| ID | Scénario | Comment vérifier | Vérifié |
|---|---|---|---|
| SYS-01 | Accès depuis la 4G | ouvrir l'URL Tailscale sur le téléphone, cadenas HTTPS vert | ⬜ |
| SYS-02 | Redémarrage automatique | éteindre/rallumer le PC : tout se relance seul | ⬜ |
| SYS-03 | Sauvegarde quotidienne | une sauvegarde datée existe chaque jour dans `data/sauvegardes/` (cron 02:00 installé, sauvegarde exécutée avec succès) | ✅ |
| SYS-04 | Restauration testée | restaurer une sauvegarde sur une copie, vérifier les données | ✅ |
| SYS-05 | Secret fort | `.env` contient un vrai secret (pas celui par défaut) | ✅ |
| SYS-06 | Journal d'audit actif | connexions et ventes apparaissent dans le journal | ✅ |

---

## 3. Définition de fini (une tâche n'est finie que si…)

1. ✅ Tous les tests de la tâche sont écrits et **verts** (`pytest` complet, pas seulement les nouveaux).
2. ✅ Le critère « ça marche si » de la phase est vérifié (voir `plan-pharmacie.md`).
3. ✅ Les cases correspondantes sont cochées ici **et** dans `suivi-progression.md`.
4. ✅ Un commit git porte le nom de la tâche (ex. `T1.3 securite.py`).
5. ✅ L'utilisateur a vu le résultat et validé.

---

## 4. Tableau de bord des tests

| Groupe | Automatiques | Manuels | Total | État |
|---|---|---|---|---|
| SEC | 24 | 0 | 24 | 24/24 ✅ |
| STO | 12 | 0 | 12 | 12/12 ✅ |
| VEN | 10 | 0 | 10 | 10/10 ✅ |
| API | 23 | 0 | 23 | 23/23 ✅ |
| ANA | 18 | 0 | 18 | 18/18 ✅ |
| AUT | 17 | 0 | 17 | 17/17 ✅ |
| TUI | 0 | 8 | 8 | 8/8 ✅ |
| WEB | 0 | 9 | 9 | 9/9 ✅ |
| IA | 0 | 6 | 6 | 5/6 🔄 |
| SYS | 0 | 6 | 6 | 4/6 🔄 |
| **Total** | **104** | **29** | **133** | **130/133** |

Mettre à jour cette ligne à chaque session : `129/132 tests vérifiés`.
