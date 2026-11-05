#!/usr/bin/env python3
"""Capture avant/après du chantier C (sessions révocables, issue #13).

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. écran de connexion ;
  2. connexion → application (tableau de bord) ;
  3. ouverture d'un NOUVEL onglet du même navigateur : que voit-on ?
     (avant : l'application, le jeton vit dans localStorage partagé ;
      après : l'écran de connexion, le jeton est en sessionStorage par onglet) ;
  4. bouton « sortie » → écran de connexion, puis test du jeton révoqué.

Prérequis : un serveur sur ADRESSE_SERVEUR, un compte pharmacien
(nom/mot de passe en arguments) et geckodriver (snap Firefox headless).
Usage : python scripts/capturer_sessions.py <nom> <motdepasse> <prefixe_sortie>
  ex.   python scripts/capturer_sessions.py dr.test motdepasse123 captures/sessions-avant
"""
import base64
import json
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
    """Pilotage direct de geckodriver (API WebDriver), comme capturer_inventaire.py."""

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

    def fenetres(self) -> list[str]:
        return httpx.get(
            f"{BASE}/session/{self.session}/window/handles", timeout=30
        ).json()["value"]

    def basculer(self, poignee: str) -> None:
        httpx.post(
            f"{BASE}/session/{self.session}/window", json={"handle": poignee}, timeout=30
        ).raise_for_status()

    def nouvel_onglet(self) -> str:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/window/new", json={"type": "tab"}, timeout=60
        )
        reponse.raise_for_status()
        return reponse.json()["value"]["handle"]

    def fermer_fenetre(self) -> None:
        httpx.delete(f"{BASE}/session/{self.session}/window", timeout=30).raise_for_status()

    def fermer(self) -> None:
        try:
            httpx.delete(f"{BASE}/session/{self.session}", timeout=30)
        except httpx.HTTPError:
            pass


def vue_visible(navigateur: Navigateur) -> str:
    """« application » si la vue connectée est affichée, sinon « connexion »."""
    classe = str(navigateur.executer(
        "return document.getElementById('vue-app').className;"
    ))
    return "application" if "cache" not in classe else "connexion"


def stockage(navigateur: Navigateur) -> dict:
    """Les clés pharmacie_* présentes dans localStorage et sessionStorage."""
    return navigateur.executer(
        """
        const cles = (s) => Object.keys(s).filter((c) => c.startsWith('pharmacie_'));
        return {
            local: cles(window.localStorage),
            session: cles(window.sessionStorage),
        };
        """
    )


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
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

        # 1. Écran de connexion.
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(lambda: "joignable" in str(navigateur.executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';"
        )), "le serveur est joignable")
        navigateur.capture(f"{prefixe}-1-ecran-connexion.png")

        # 2. Connexion → application.
        navigateur.remplir("#champ-nom", nom)
        navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
        navigateur.cliquer('#formulaire-connexion button[type="submit"]')
        attendre(
            lambda: vue_visible(navigateur) == "application",
            "la connexion mène à l'application",
        )
        attendre(
            lambda: (str(navigateur.executer(
                "const e = document.getElementById('stat-medicaments');"
                " return e ? e.textContent : '';"
            )) or "").strip() not in ("", "—"),
            "le tableau de bord se charge",
        )
        time.sleep(0.5)
        navigateur.capture(f"{prefixe}-2-application-connectee.png")
        print("Stockage après connexion :", json.dumps(stockage(navigateur)))

        # 3. Nouvel onglet du même navigateur : que voit-on ?
        poignee_origine = navigateur.fenetres()[0]
        poignee_nouvelle = navigateur.nouvel_onglet()
        navigateur.basculer(poignee_nouvelle)
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(lambda: "joignable" in str(navigateur.executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';"
        )), "le nouvel onglet est chargé")
        time.sleep(1.0)
        print("Vue du nouvel onglet :", vue_visible(navigateur))
        navigateur.capture(f"{prefixe}-3-onglet-rouvert.png")
        navigateur.fermer_fenetre()
        navigateur.basculer(poignee_origine)

        # 4. Déconnexion (bouton « sortie ») puis test du jeton.
        jeton = navigateur.executer(
            "return sessionStorage.getItem('pharmacie_jeton')"
            " || localStorage.getItem('pharmacie_jeton') || null;"
        )
        navigateur.cliquer("#bouton-deconnexion")
        attendre(
            lambda: vue_visible(navigateur) == "connexion",
            "le bouton sortie ramène à la connexion",
        )
        navigateur.capture(f"{prefixe}-4-apres-deconnexion.png")
        statut = navigateur.executer(
            """
            const jeton = arguments[0];
            return fetch('/api/medicaments', {headers: {Authorization: 'Bearer ' + jeton}})
                .then((r) => r.status)
                .catch(() => 0);
            """,
            [jeton],
        )
        print("Statut du jeton après déconnexion (401 = révoqué) :", statut)
    finally:
        if navigateur is not None:
            navigateur.fermer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
