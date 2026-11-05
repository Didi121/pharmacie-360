#!/usr/bin/env python3
"""Capture avant/après du chantier B PR 3 (inventaire en deux temps).

Prérequis : un serveur qui tourne sur ADRESSE_SERVEUR, un compte pharmacien
(nom/mot de passe en arguments) et geckodriver (snap Firefox headless).
Usage : python scripts/capturer_inventaire.py <nom> <motdepasse> <sortie.png> <vue>
  vue : inventaire | tableau
"""
import base64
import os
import subprocess
import sys
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8000")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


def attendre(condition, description, essais=240, pause=0.5):
    for _ in range(essais):
        try:
            if condition():
                return
        except Exception:
            pass
        time.sleep(pause)
    raise AssertionError(f"Condition jamais remplie : {description}")


def geckodriver_pret() -> bool:
    try:
        return httpx.get(f"{BASE}/status", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


class Navigateur:
    def __init__(self, session_id: str):
        self.session = session_id

    def executer(self, script: str, args=None) -> object:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/execute/sync",
            json={"script": script, "args": args or []},
            timeout=60,
        )
        reponse.raise_for_status()
        return reponse.json()["value"]

    def _element(self, selecteur: str) -> str:
        for _ in range(10):
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element",
                json={"using": "css selector", "value": selecteur},
                timeout=30,
            )
            if reponse.status_code == 200:
                return reponse.json()["value"][CLE_ELEMENT]
            if "no such element" not in reponse.text:
                reponse.raise_for_status()
            time.sleep(0.5)
        raise AssertionError(f"Élément introuvable : {selecteur}")

    def remplir(self, selecteur: str, texte: str) -> None:
        identifiant = self._element(selecteur)
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/clear", json={}, timeout=30
        ).raise_for_status()
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/value",
            json={"text": texte, "value": list(texte)},
            timeout=30,
        ).raise_for_status()

    def cliquer(self, selecteur: str) -> None:
        identifiant = self._element(selecteur)
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/click", json={}, timeout=30
        ).raise_for_status()

    def url(self, adresse: str) -> None:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/url", json={"url": adresse}, timeout=60
        )
        reponse.raise_for_status()

    def taille(self, largeur: int, hauteur: int) -> None:
        httpx.post(
            f"{BASE}/session/{self.session}/window/rect",
            json={"width": largeur, "height": hauteur},
            timeout=30,
        ).raise_for_status()

    def capture(self, chemin: str) -> None:
        reponse = httpx.get(f"{BASE}/session/{self.session}/screenshot", timeout=60)
        reponse.raise_for_status()
        with open(chemin, "wb") as fichier:
            fichier.write(base64.b64decode(reponse.json()["value"]))
        print(f"Capture enregistrée : {chemin}")

    def fermer(self) -> None:
        try:
            httpx.delete(f"{BASE}/session/{self.session}", timeout=30)
        except httpx.HTTPError:
            pass


def main() -> int:
    nom, mot_de_passe, sortie, vue = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    if not geckodriver_pret():
        subprocess.Popen(
            ["geckodriver", "--port", str(PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    navigateur = None
    try:
        attendre(geckodriver_pret, "geckodriver prêt", essais=240)
        reponse = httpx.post(
            f"{BASE}/session",
            json={"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": ["-headless"]}}}},
            timeout=120,
        )
        reponse.raise_for_status()
        navigateur = Navigateur(reponse.json()["value"]["sessionId"])
        navigateur.taille(1280, 900)

        # Connexion.
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(lambda: "joignable" in navigateur.executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';"
        ), "le serveur est joignable")
        navigateur.remplir("#champ-nom", nom)
        navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
        navigateur.cliquer('#formulaire-connexion button[type="submit"]')
        attendre(
            lambda: "cache" not in navigateur.executer(
                "return document.getElementById('vue-app').className;"
            ),
            "la connexion mène à l'application",
        )

        if vue == "inventaire":
            navigateur.cliquer('.barre-navigation button[data-vue="inventaire"]')
            attendre(
                lambda: navigateur.executer(
                    "return document.querySelectorAll('#liste-inventaire li').length >= 1;"
                ),
                "la liste d'inventaire s'affiche",
            )
            # Saisie d'un comptage (7 au lieu du théorique) puis enregistrement.
            navigateur.executer(
                "const c = document.querySelector('[data-compte]'); c.value = '7';"
                " c.dispatchEvent(new Event('input')); return c.value;"
            )
            time.sleep(0.5)
            navigateur.cliquer("#bouton-inventaire")
            # L'affichage du résultat diffère entre l'ancienne et la nouvelle
            # version (et l'ancienne l'efface aussitôt) : on laisse le temps
            # au rendu puis on capture, sans attendre un texte précis.
            time.sleep(2.5)
            navigateur.capture(sortie)
            print("Vue inventaire (comptage enregistré) capturée.")
        elif vue == "tableau":
            attendre(
                lambda: (navigateur.executer(
                    "const e = document.getElementById('stat-medicaments');"
                    " return e ? e.textContent : '';"
                ) or "").strip() not in ("", "—"),
                "le tableau de bord se charge",
            )
            time.sleep(0.5)
            navigateur.capture(sortie)
            print("Vue tableau de bord (péremptions) capturée.")
        else:
            raise ValueError(f"Vue inconnue : {vue}")
    finally:
        if navigateur is not None:
            navigateur.fermer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
