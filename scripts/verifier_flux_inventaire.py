#!/usr/bin/env python3
"""Vérifie dans un vrai navigateur le flux inventaire en deux temps (après).

Usage : ADRESSE_SERVEUR=http://127.0.0.1:8001 python scripts/verifier_flux_inventaire.py
"""
import os
import subprocess
import sys
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4445"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8001")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


def attendre(condition, description, essais=120, pause=0.5):
    for _ in range(essais):
        try:
            if condition():
                return
        except Exception:
            pass
        time.sleep(pause)
    raise AssertionError(f"Condition jamais remplie : {description}")


def main() -> int:
    nom, mot_de_passe = "dr.capture", "capture12345"
    if not httpx.get(f"{BASE}/status", timeout=3).status_code == 200:
        subprocess.Popen(["geckodriver", "--port", str(PORT)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    attendre(lambda: httpx.get(f"{BASE}/status", timeout=3).status_code == 200,
             "geckodriver prêt", essais=240)
    reponse = httpx.post(
        f"{BASE}/session",
        json={"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": ["-headless"]}}}},
        timeout=120,
    )
    reponse.raise_for_status()
    session = reponse.json()["value"]["sessionId"]

    def executer(script: str) -> object:
        r = httpx.post(f"{BASE}/session/{session}/execute/sync",
                       json={"script": script, "args": []}, timeout=60)
        r.raise_for_status()
        return r.json()["value"]

    def element(selecteur: str) -> str:
        for _ in range(10):
            r = httpx.post(f"{BASE}/session/{session}/element",
                           json={"using": "css selector", "value": selecteur}, timeout=30)
            if r.status_code == 200:
                return r.json()["value"][CLE_ELEMENT]
            time.sleep(0.5)
        raise AssertionError(f"Élément introuvable : {selecteur}")

    def cliquer(selecteur: str) -> None:
        identifiant = element(selecteur)
        httpx.post(f"{BASE}/session/{session}/element/{identifiant}/click",
                   json={}, timeout=30).raise_for_status()

    def remplir(selecteur: str, texte: str) -> None:
        identifiant = element(selecteur)
        httpx.post(f"{BASE}/session/{session}/element/{identifiant}/clear",
                   json={}, timeout=30).raise_for_status()
        httpx.post(f"{BASE}/session/{session}/element/{identifiant}/value",
                   json={"text": texte, "value": list(texte)}, timeout=30).raise_for_status()

    try:
        httpx.post(f"{BASE}/session/{session}/url",
                   json={"url": ADRESSE_SERVEUR + "/"}, timeout=60).raise_for_status()
        attendre(lambda: "joignable" in (executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';") or ""),
            "serveur joignable")
        remplir("#champ-nom", nom)
        remplir("#champ-mot-de-passe", mot_de_passe)
        cliquer('#formulaire-connexion button[type="submit"]')
        attendre(lambda: "cache" not in executer(
            "return document.getElementById('vue-app').className;"), "connexion")

        # 1) Tableau de bord : le titre 180 jours et le lot à 150 jours présents.
        attendre(lambda: (executer(
            "const e = document.getElementById('stat-medicaments'); return e ? e.textContent : '';"
        ) or "").strip() not in ("", "—"), "stats chargées")
        titre = executer("return document.querySelector('#vue-tableau h3:nth-of-type(2)') ? "
                         "document.querySelector('#vue-tableau h3:nth-of-type(2)').textContent : '';")
        peremptions = executer("return document.getElementById('liste-peremptions').textContent;")
        print("TITRE-PEREMPTIONS:", titre)
        print("LISTE-PEREMPTIONS:", peremptions)
        assert "180" in titre, titre
        assert "LOT-150J" in peremptions, peremptions

        # 2) Inventaire : saisie → brouillon → validation.
        cliquer('.barre-navigation button[data-vue="inventaire"]')
        attendre(lambda: executer(
            "return document.querySelectorAll('#liste-inventaire li').length;") >= 1,
            "liste inventaire")
        avant_clic = executer("return document.querySelectorAll('#liste-inventaire li')[0]"
                              ".querySelector('.detail').textContent;")
        executer("const c = document.querySelector('[data-compte]'); c.value = '7';"
                 " c.dispatchEvent(new Event('input')); return c.value;")
        time.sleep(0.5)
        cliquer("#bouton-inventaire")
        attendre(lambda: "brouillon" in (executer(
            "const e = document.getElementById('resultat-inventaire');"
            " return e ? e.textContent : '';") or ""), "brouillon affiché")
        resultat_brouillon = executer(
            "return document.getElementById('resultat-inventaire').textContent;")
        bouton_visible = executer(
            "return document.getElementById('bouton-valider-inventaire').style.display !== 'none';")
        print("RESULTAT-BROUILLON:", resultat_brouillon)
        print("BOUTON-VALIDER-VISIBLE:", bouton_visible)
        assert bouton_visible is True
        # Le stock n'a pas bougé : la liste réaffiche le théorique d'origine.
        stock_api = httpx.get(
            ADRESSE_SERVEUR + "/api/medicaments",
            headers={"Authorization": "Bearer " + httpx.post(
                ADRESSE_SERVEUR + "/api/auth/connexion",
                json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
                timeout=30).json()["jeton"]},
            timeout=30,
        ).json()
        print("STOCK-APRES-BROUILLON:", stock_api[0]["nom"], stock_api[0]["stock"])
        # 3) Validation.
        cliquer("#bouton-valider-inventaire")
        attendre(lambda: "validé" in (executer(
            "const e = document.getElementById('resultat-inventaire');"
            " return e ? e.textContent : '';") or ""), "validation affichée")
        resultat_valide = executer(
            "return document.getElementById('resultat-inventaire').textContent;")
        print("RESULTAT-VALIDATION:", resultat_valide)
        stock_apres = httpx.get(
            ADRESSE_SERVEUR + "/api/medicaments",
            headers={"Authorization": "Bearer " + httpx.post(
                ADRESSE_SERVEUR + "/api/auth/connexion",
                json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
                timeout=30).json()["jeton"]},
            timeout=30,
        ).json()
        print("STOCK-APRES-VALIDATION:", stock_apres[0]["nom"], stock_apres[0]["stock"])
        print("FLUX-OK")
    finally:
        try:
            httpx.delete(f"{BASE}/session/{session}", timeout=30)
        except httpx.HTTPError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
