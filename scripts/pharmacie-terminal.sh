#!/usr/bin/env bash
# Lance l'interface terminal de Pharmacie 360 (Textual, cliquable).
#
# Utilisation :
#   scripts/pharmacie-terminal.sh
#   PHARMACIE_SERVEUR=http://192.168.x.x:8000 scripts/pharmacie-terminal.sh
#
# Le serveur doit tourner : le script le vérifie et propose de le démarrer
# (systemctl --user start pharmacie) s'il ne répond pas.
set -euo pipefail

# Dossier du projet : le parent de scripts/.
PROJET="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJET"

ADRESSE="${PHARMACIE_SERVEUR:-http://127.0.0.1:8000}"

# 1. Vérifie que le serveur répond.
if ! curl -s -m 3 "$ADRESSE/api/sante" > /dev/null 2>&1; then
    echo "⚠ Le serveur ne répond pas sur $ADRESSE"
    if systemctl --user list-unit-files pharmacie.service > /dev/null 2>&1; then
        read -r -p "Le démarrer maintenant ? [o/N] " reponse
        case "$reponse" in
            [oOyY]*)
                systemctl --user start pharmacie
                sleep 2
                if ! curl -s -m 3 "$ADRESSE/api/sante" > /dev/null 2>&1; then
                    echo "❌ Le serveur ne répond toujours pas. Vérifiez : systemctl --user status pharmacie"
                    exit 1
                fi
                echo "✅ Serveur démarré."
                ;;
            *)
                echo "Lancez-le vous-même : systemctl --user start pharmacie"
                ;;
        esac
    else
        echo "Démarrez-le : systemctl --user start pharmacie"
    fi
fi

# 2. Lance l'interface terminal avec le Python du venv.
exec .venv/bin/python -m client_terminal
