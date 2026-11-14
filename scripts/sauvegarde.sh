#!/usr/bin/env bash
# Sauvegarde de la base SQLite de Pharmacie 360.
#
# - Utilise l'API de sauvegarde de SQLite : sûre MÊME pendant que le serveur tourne.
# - Conserve les 30 sauvegardes les plus récentes (rotation automatique).
# - Trace chaque résultat en local (SA-04) : succès ou échec, taille, empreinte.
#   Si cette trace échoue, la copie est CONSERVÉE et le script sort en succès
#   dès que la copie existe.
# - Usage : bash scripts/sauvegarde.sh
# - Automatisation : voir GUIDE-MAINTENANCE.md §3 (cron quotidien).
set -uo pipefail

PROJET="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJET"

# Variables surchargeables pour les tests et les installations déplacées.
BASE="${PHARMACIE_BASE:-$PROJET/serveur/data/pharmacie.db}"
DOSSIER="${PHARMACIE_SAUVEGARDES:-$PROJET/serveur/data/sauvegardes}"
PYTHON="${PHARMACIE_PYTHON:-$PROJET/.venv/bin/python}"
export PHARMACIE_BASE="$BASE"

HORODATAGE="$(date +%F_%H-%M-%S)"
DESTINATION="$DOSSIER/pharmacie-$HORODATAGE.db"

if [ ! -f "$BASE" ]; then
    echo "Aucune base à sauvegarder : $BASE" >&2
    exit 1
fi

mkdir -p "$DOSSIER" 2>/dev/null || true

COPIE=0
if "$PYTHON" - "$BASE" "$DESTINATION" <<'PY'
import sqlite3
import sys

source, destination = sys.argv[1], sys.argv[2]
# La méthode backup() copie la base de façon cohérente, même si le serveur
# écrit en même temps (c'est la façon officielle de sauvegarder SQLite).
# timeout=5 : attendre jusqu'à 5 s si la base est verrouillée un court instant.
source_conn = sqlite3.connect(source, timeout=5)
destination_conn = sqlite3.connect(destination, timeout=5)
try:
    source_conn.backup(destination_conn)
finally:
    destination_conn.close()
    source_conn.close()
print("Sauvegarde créée :", destination)
PY
then
    COPIE=1
else
    # Ne jamais laisser un fichier partiel faire croire à une copie valable.
    rm -f "$DESTINATION" 2>/dev/null || true
    echo "Échec de la copie de la base." >&2
fi

# Trace locale (SA-04). Elle ne doit JAMAIS faire perdre une copie réussie :
# si l'écriture échoue, on prévient et on continue.
if [ "$COPIE" -eq 1 ]; then
    "$PYTHON" -m scripts.enregistrer_sauvegarde "$DESTINATION" 2>/dev/null \
        || echo "Avertissement : trace de sauvegarde non écrite (la copie reste)." >&2
else
    "$PYTHON" -m scripts.enregistrer_sauvegarde "$DESTINATION" --echec 2>/dev/null \
        || echo "Avertissement : trace de l'échec non écrite." >&2
fi

# Rotation : ne garder que les 30 plus récentes (comportement inchangé).
ls -1t "$DOSSIER"/pharmacie-*.db 2>/dev/null | tail -n +31 | xargs -r rm -f

echo "Sauvegardes disponibles : $(ls -1 "$DOSSIER"/pharmacie-*.db 2>/dev/null | wc -l)"

if [ "$COPIE" -ne 1 ]; then
    exit 1
fi
