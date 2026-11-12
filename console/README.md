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

## Émettre une licence (SA-07)

```bash
python -m console.scripts.creer_licence \
  --officine-id 1 --operateur admin \
  --formule essai --expire-le 2027-11-12
```

La clé `P360-XXXX-XXXX-XXXX` s'affiche **une seule fois**. La base ne garde
que son empreinte SHA-256 et ses 4 derniers caractères ; le journal
`journal_console` est append-only (aucun UPDATE ni DELETE).

## Tests

```bash
cd console && pytest -q
```

La suite de la caisse reste séparée (`pytest` à la racine).
