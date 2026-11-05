#!/usr/bin/env python3
"""Capture avant/après du chantier G (issue #17) : TVA du formulaire produit
et TVA de la facture interne.

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. le formulaire produit (champ « TVA % » : vide = taux global avant,
     vide = exonéré après) ;
  2. UNE VENTE de 1 × « Paracétamol 500 mg » à 300 FCFA, enregistrée par l'API
     (le produit n'a pas de taux explicite : taxé à 18 % avant, exonéré après),
     puis sa facture interne (TVA 46 FCFA avant, TVA 0 FCFA après).

Le script crée lui-même la vente qu'il capture (une par exécution) : exécuté
une fois sur l'ancien code puis une fois sur le nouveau, il produit les deux
volets de la comparaison (la facture la plus récente est celle qui est
capturée).

Prérequis : un serveur sur ADRESSE_SERVEUR, un compte pharmacien
(nom/mot de passe en arguments) et geckodriver (snap Firefox headless).
Usage : python scripts/capturer_champ_g.py <nom> <motdepasse> <prefixe_sortie>
  ex.   python scripts/capturer_champ_g.py dr.capture capture12345 captures/tva-avant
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
    """Pilotage direct de geckodriver (API WebDriver), comme capturer_sessions.py."""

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


def enregistrer_vente_de_demonstration(nom: str, mot_de_passe: str) -> dict:
    """Connecte le compte puis vend 1 × le premier article du catalogue (API)."""
    reponse = httpx.post(
        f"{ADRESSE_SERVEUR}/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
        timeout=30,
    )
    reponse.raise_for_status()
    jeton = reponse.json()["jeton"]
    entetes = {"Authorization": f"Bearer {jeton}"}
    articles = httpx.get(
        f"{ADRESSE_SERVEUR}/api/medicaments", headers=entetes, timeout=30
    ).json()
    assert articles, "aucun article dans la base de capture"
    vente = httpx.post(
        f"{ADRESSE_SERVEUR}/api/ventes",
        headers=entetes,
        json={"lignes": [{"medicament_id": articles[0]["id"], "quantite": 1}]},
        timeout=30,
    )
    vente.raise_for_status()
    return vente.json()


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
    vente = enregistrer_vente_de_demonstration(nom, mot_de_passe)
    print(f"Vente n°{vente['id']} enregistrée : facture {vente['facture_numero']}, "
          f"TVA {vente['tva_min']} FCFA, HT {vente['ht_min']} FCFA")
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
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(lambda: "joignable" in str(navigateur.executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';"
        )), "le serveur est joignable")
        navigateur.remplir("#champ-nom", nom)
        navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
        navigateur.cliquer('#formulaire-connexion button[type="submit"]')
        attendre(
            lambda: "cache" not in str(navigateur.executer(
                "return document.getElementById('vue-app').className;"
            )),
            "la connexion mène à l'application",
        )

        # 1. Formulaire produit (champ TVA %).
        navigateur.cliquer('button[data-vue="produits"]')
        attendre(
            lambda: "cache" not in str(navigateur.executer(
                "return document.getElementById('vue-produits').className;"
            )),
            "la vue produits s'affiche",
        )
        time.sleep(0.5)
        navigateur.capture(f"{prefixe}-1-formulaire-produit-tva.png")

        # 2. Facture de la vente enregistrée (la plus récente).
        navigateur.cliquer('button[data-vue="ventes"]')
        attendre(
            lambda: str(navigateur.executer(
                "const e = document.getElementById('liste-ventes');"
                " return e ? e.innerHTML : '';"
            )).count("data-detail-vente") >= 1,
            "la liste des ventes contient la vente",
        )
        navigateur.cliquer('button[data-detail-vente]')
        attendre(
            lambda: "TVA" in str(navigateur.executer(
                "const e = document.getElementById('detail-vente');"
                " return e ? e.textContent : '';"
            )),
            "le détail de la facture s'affiche",
        )
        time.sleep(0.5)
        navigateur.capture(f"{prefixe}-2-facture-tva.png")
    finally:
        if navigateur is not None:
            navigateur.fermer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
