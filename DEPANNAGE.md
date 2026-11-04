# Dépannage — Pharmacie 360

> Face à un problème : **1)** lire cette table · **2)** appliquer la solution ·
> **3)** consigner dans `JOURNAL-PROJET.md` si c'était inattendu.
> Tous les chemins sont donnés depuis la racine du projet (`pharmacie/`).

---

## Avant tout : les 3 réflexes

1. **Lire les journaux du serveur** : la console (développement) ou `journalctl -u pharmacie -f` (production). Le message d'erreur dit presque toujours la vérité.
2. **Lancer les tests** : `pytest`. Si des tests échouent, le problème est dans le code, pas dans l'utilisation.
3. **Vérifier `.env`** : un secret manquant ou un chemin faux casse souvent tout.

---

## Serveur

| Symptôme | Cause probable | Solution |
|---|---|---|
| « Address already in use » | Un serveur tourne déjà (port 8000 occupé) | Arrêter l'autre (`Ctrl+C` dans sa fenêtre, ou `sudo fuser -k 8000/tcp`), ou lancer sur un autre port : `--port 8001` |
| « ModuleNotFoundError: No module named 'serveur' » | Commande lancée depuis le mauvais dossier | Se placer à la racine du projet (`cd pharmacie`) avant de lancer uvicorn/pytest |
| « No module named 'fastapi' » | Environnement virtuel non activé ou dépendances non installées | `source .venv/bin/activate` puis `pip install -r requirements.txt` |
| Le serveur démarre puis se coupe aussitôt | Erreur dans le code au démarrage | Lire le message complet ; corriger puis relancer |
| « database is locked » | Deux processus écrivent en même temps dans la base | Fermer les autres serveurs/scripts ; le mode WAL doit être actif (il l'est par défaut) |
| « database disk image is malformed » | Fichier base corrompu (coupure de courant…) | **Restaurer la dernière sauvegarde** (voir `GUIDE-MAINTENANCE.md` §4) |

## Réseau et téléphone/tablette

| Symptôme | Cause probable | Solution |
|---|---|---|
| Le téléphone n'affiche rien | Pas sur le même réseau Tailscale | Connecter le téléphone au **tailnet** (même compte Tailscale, `tailscale status`) |
| « Impossible de se connecter » | Tailscale pas démarré sur le PC | Sur le PC : `tailscale up` puis `tailscale serve --bg 8000` (§9) ; sur le téléphone, ouvrir l'adresse Tailscale du PC |
| Connexion refusée alors que l'adresse est bonne | Serveur lancé en `127.0.0.1` (normal : il n'écoute que le PC) | Le téléphone doit passer par Tailscale (§9) ; ne jamais relancer avec `--host 0.0.0.0` (SECURITE.md règle 1) |
| Accès distant impossible (4G) | Tailscale pas démarré ou appareil pas autorisé | `tailscale status` ; vérifier que le téléphone apparaît ; `tailscale serve --bg 8000` sur le PC |
| La page est vieille / données figées | Page non rechargée | Recharger la page (le temps réel est activé en phase 4 ; en attendant : recharger) |

## Comptes et connexion

| Symptôme | Cause probable | Solution |
|---|---|---|
| « Nom d'utilisateur ou mot de passe incorrect » | Faute de frappe, ou compte inexistant | Vérifier la casse et les espaces ; recréer le compte si besoin (`creer_compte`) |
| Mot de passe oublié | — | `python -m scripts.reinitialiser_mot_de_passe <nom> <nouveau_mdp>` (phase 6) |
| « Jeton invalide ou expiré » | La session a expiré (12 h) | Se reconnecter : c'est normal et voulu |
| « 403 » (accès refusé) | Le rôle ne permet pas l'action | Un vendeur ne peut pas modifier le stock ni l'historique ; se connecter en pharmacien |
| « Ce nom d'utilisateur existe déjà » | Compte déjà créé | Réutiliser ce compte ou choisir un autre nom |
| « Le mot de passe doit contenir au moins 8 caractères » | Mot de passe trop court | Choisir un mot de passe plus long |

## Interface terminal (Textual)

| Symptôme | Cause probable | Solution |
|---|---|---|
| L'écran est vide ou cassé | Terminal trop petit | Agrandir la fenêtre du terminal (minimum ~80×24) |
| Rien ne se met à jour | Appel réseau en cours | Attendre ; si cela dure, vérifier que le serveur tourne (voir section Serveur) |
| « No module named 'textual' » | Dépendance non installée | `pip install -r requirements.txt` |

## Mises à jour

| Symptôme | Cause probable | Solution |
|---|---|---|
| Après `pip install`, tout casse | Une dépendance a changé de comportement | Recréer l'environnement (ci-dessous) et, si le problème persiste, revenir à la version précédente notée dans `requirements.txt` |
| Git refuse de committer | Identité non configurée | `git config user.name "Votre nom"` et `git config user.email "vous@exemple.com"` |

---

## Tout reconstruire (solution de dernier recours)

Si rien ne fonctionne et que le code n'a pas changé, repartir de zéro **sans perdre les données** :

```bash
cd pharmacie
rm -rf .venv                          # supprime uniquement l'environnement, PAS la base
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest                                # si vert : le problème venait de l'environnement
```

⚠ **Ne jamais** supprimer `serveur/data/` ni `.env` : ce sont les données et les secrets.

---

## Si rien ne marche

Noter précisément avant de demander de l'aide (au modèle ou à quelqu'un) :
1. La **commande exacte** lancée et le **dossier** où elle a été lancée ;
2. Le **message d'erreur complet**, copié tel quel ;
3. Ce qui a été **fait juste avant** (mise à jour ? redémarrage ? coupure de courant ?) ;
4. Le résultat de `pytest`.
