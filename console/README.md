# Console Super admin — Pharmacie 360

Programme **séparé** de la caisse : sa propre base (`console/data/console.db`),
son propre secret (`CONSOLE_SECRET`) et son propre port (**8100**). Elle
n'importe pas `serveur` et n'ouvre jamais `serveur/data/pharmacie.db`.

## Démarrage (depuis la racine du projet)

```bash
pip install -r console/requirements.txt
cp console/.env.example console/.env    # puis changer CONSOLE_SECRET
python -m console.scripts.creer_operateur admin 'un-mot-de-passe-solide'
uvicorn console.main:app --host 127.0.0.1 --port 8100
```

- `GET /api/sante` → `{"etat": "ok", "service": "console"}`
- `POST /api/auth/connexion` → jeton JWT ou 401 uniforme
- `GET /api/auth/moi` → opérateur du jeton
- `POST /api/auth/operateurs` → création d'un second opérateur (jeton requis, SA-21)
- `POST /api/auth/operateurs/{id}/desactivation` → désactivation (pas le dernier actif)

## Maintenance à distance (SA-17)

L'opérateur ne peut pas ouvrir l'accès. Le pharmacien le fait sur la caisse ;
la console reçoit une remontée signée et rappelle la caisse déjà joignable
(`CONSOLE_URL_OFFICINE`, souvent l'adresse Tailscale). Aucun port nouveau.

`PHARMACIE_CONSOLE_WRAP` (caisse) et `CONSOLE_SECRET` (console) doivent être
**la même chaîne, 32 caractères minimum** : le jeton de maintenance voyage
chiffré (Fernet) et n'est pas écrit dans les journaux.

## Émettre une licence (SA-07)

```bash
python -m console.scripts.creer_licence \
  --officine-id 1 --operateur admin \
  --formule essai --expire-le 2027-11-12
```

La clé `P360-XXXX-XXXX-XXXX` s'affiche **une seule fois**. La base ne garde
que son empreinte SHA-256 et ses 4 derniers caractères ; le journal
`journal_console` est append-only (aucun UPDATE ni DELETE).

## Activation d'une officine (SA-09)

`POST /api/activation` est la seule route qui n'exige pas de signature
d'officine : elle est protégée par TLS et par la clé de licence. Corps :

Le serveur de l'officine exige **HTTPS** pour une console distante ; `http://`
n'est accepté que sur `localhost` ou une adresse loopback, pour une console
hébergée sur la même machine et les tests.

```json
{
  "cle_licence": "P360-XXXX-XXXX-XXXX",
  "cle_publique": "<clé Ed25519 base64 de l'officine>",
  "id_public": "<UUID de l'officine>",
  "nom": "Pharmacie du Marché",
  "ville": "Cotonou"
}
```

Réponse `200` :

```json
{
  "id_public": "<UUID>",
  "statut": "active",
  "formule": "essai",
  "expire_le": "2027-11-12",
  "cle_publique_console": "<clé Ed25519 base64 de la console>"
}
```

- clé inconnue ou mal formée → **401** `{"detail":"Clé refusée."}` ;
- licence déjà liée à une autre clé publique → **409**, même message ;
- même clé + même clé publique → **200**, même réponse, aucune deuxième
  officine (idempotent) ;
- 5 échecs par adresse en 15 minutes → **429** ; un succès remet le
  compteur à zéro.

La clé de licence n'est écrite ni dans la base ni dans `journal_console`.
La clé privée de la console est celle de SA-08
(`console/data/cles/console.key`). Côté officine, la clé publique renvoyée
est épinglée dans `officine.cle_publique_console` (schéma v7).

## Remontées signées (SA-08)

`POST /api/remontees` n'accepte que les requêtes dont la signature Ed25519,
l'horodatage et le nonce sont valides. Aucune donnée métier n'est encore
stockée : SA-10 ouvrira la boîte de réception.

En-têtes attendus :

| En-tête | Contenu |
|---|---|
| `X-Officine-Id` | UUID public de l'officine |
| `X-Horodatage` | secondes Unix |
| `X-Nonce` | UUID, unique par officine |
| `X-Signature` | signature Ed25519 **base64 standard** |

La signature porte sur cinq lignes UTF-8, sans espace superflu et **sans fin de
ligne ajoutée** :

```
POST
/api/remontees
1700000000
6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c
<hex sha256 du corps brut>
```

La console refuse d'un **401 uniforme** si l'horloge s'écarte de plus de
5 minutes, si le nonce a déjà été vu pour cette officine, si la clé publique ne
correspond pas ou si le corps a été modifié. Le nonce n'est consommé qu'après
une signature valide ; il est oublié après 24 heures.

La réponse `200` (`{"recu":true}`) porte `X-Signature-Console`, calculée de la
même façon avec les en-têtes de la requête (même méthode, même chemin, même
horodatage, même nonce) et l'empreinte du corps de la réponse.

La clé privée de la console est créée au premier usage dans
`console/data/cles/console.key` (32 octets bruts, droits `0600`, dossier
`0700`). Elle est **ignorée par git** et doit être sauvegardée avec la base.
Pour afficher la clé publique à épingler côté officine :

```bash
python -c "from console import cles; print(cles.cle_publique_base64())"
```

Le vecteur de référence (graine de test factice, corps, horodatage, nonce et
signature attendue) est figé dans `console/tests/test_signature.py`.

## Tests

```bash
cd console && pytest -q
```

La suite de la caisse reste séparée (`pytest` à la racine).
