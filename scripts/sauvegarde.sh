#!/usr/bin/env bash
# Sauvegarde de la base SQLite de Pharmacie 360.
#
# - Utilise l'API de sauvegarde de SQLite : sûre MÊME pendant que le serveur tourne.
# - Conserve les 30 sauvegardes les plus récentes (rotation automatique).
# - Usage : bash scripts/sauvegarde.sh
# - Automatisation : voir GUIDE-MAINTENANCE.md §3 (cron quotidien).
set -euo pipefail

PROJET="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$PROJET/serveur/data/pharmacie.db"
DOSSIER="$PROJET/serveur/data/sauvegardes"
HORODATAGE="$(date +%F_%H-%M-%S)"
DESTINATION="$DOSSIER/pharmacie-$HORODATAGE.db"
PYTHON="$PROJET/.venv/bin/python"

if [ ! -f "$BASE" ]; then
    echo "Aucune base à sauvegarder : $BASE" >&2
    exit 1
fi

mkdir -p "$DOSSIER"

"$PYTHON" - "$BASE" "$DESTINATION" <<'PY'
import sqlite3
import sys

source, destination = sys.argv[1], sys.argv[2]
# La méthode backup() copie la base de façon cohérente, même si le serveur
# écrit en même temps (c'est la façon officielle de sauvegarder SQLite).
# timeout=5 : attendre jusqu'à 5 s si la base est verrouillée un court instant.
sqlite3.connect(source, timeout=5).backup(sqlite3.connect(destination, timeout=5))
print("Sauvegarde créée :", destination)
PY

# Rotation : ne garder que les 30 plus récentes.
ls -1t "$DOSSIER"/pharmacie-*.db 2>/dev/null | tail -n +31 | xargs -r rm -f

echo "Sauvegardes disponibles : $(ls -1 "$DOSSIER"/pharmacie-*.db | wc -l)"
