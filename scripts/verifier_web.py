"""Vérification du client web dans un VRAI navigateur (Firefox headless).

Prérequis : le serveur tourne (uvicorn) avec un compte et des articles ;
geckodriver doit être installé (le script le démarre lui-même).

Usage :
    python -m scripts.verifier_web <nom_utilisateur> <mot_de_passe>

Étapes : page servie (WEB-01), connexion (WEB-02), tableau de bord (WEB-03),
stock + recherche (WEB-04), caisse complète (WEB-05), chat (IA-05), temps réel
(WEB-07), mise en page étroite 360 px (WEB-06).
"""
import subprocess
import sys
import time

import httpx

PORT = 4444
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = "http://127.0.0.1:8000"


def attendre(condition, description, essais=80, pause=0.5):
    """Réessaie jusqu'à ce que la condition (fonction) soit vraie."""
    for _ in range(essais):
        if condition():
            return
        time.sleep(pause)
    raise AssertionError(f"Condition jamais remplie : {description}")


class Navigateur:
    """Pilote un Firefox headless via le protocole WebDriver (sans dépendance)."""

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

    def fermer(self) -> None:
        try:
            httpx.delete(f"{BASE}/session/{self.session}", timeout=30)
        except httpx.HTTPError:
            pass


def verifier(nom: str, mot_de_passe: str) -> int:
    geckodriver = subprocess.Popen(
        ["geckodriver", "--port", str(PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    navigateur = None
    try:
        # 0. geckodriver prêt, puis session Firefox headless.
        attendre(
            lambda: httpx.get(f"{BASE}/status", timeout=5).status_code == 200,
            "geckodriver prêt",
        )
        reponse = httpx.post(
            f"{BASE}/session",
            json={"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": ["-headless"]}}}},
            timeout=120,
        )
        reponse.raise_for_status()
        navigateur = Navigateur(reponse.json()["value"]["sessionId"])
        navigateur.taille(360, 800)  # taille d'un téléphone
        print("Firefox headless démarré (360 × 800).")

        # 1. La page se charge (WEB-01).
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(
            lambda: navigateur.executer(
                "return !document.getElementById('vue-connexion').classList.contains('cache');"
            ),
            "la page de connexion s'affiche",
        )
        attendre(
            lambda: "joignable" in str(navigateur.executer(
                "return document.getElementById('etat-serveur').textContent;"
            )),
            "le serveur est joignable",
        )
        print("1. La page se charge, le serveur répond ✓ (WEB-01)")

        # 2. Connexion dans le navigateur (WEB-02).
        navigateur.executer(
            "document.getElementById('champ-nom').value = arguments[0];"
            "document.getElementById('champ-mot_de_passe').value = arguments[1];"
            "document.getElementById('formulaire-connexion').requestSubmit();",
            [nom, mot_de_passe],
        )
        attendre(
            lambda: navigateur.executer(
                "return !document.getElementById('vue-app').classList.contains('cache');"
            ),
            "la connexion mène à l'application",
        )
        print("2. Connexion réussie dans le navigateur ✓ (WEB-02)")

        # 3. Tableau de bord (WEB-03).
        attendre(
            lambda: navigateur.executer(
                "return document.getElementById('stat-alertes').textContent === '0';"
            ),
            "les statistiques se chargent",
        )
        attendre(
            lambda: "Aucune alerte" in str(navigateur.executer(
                "return document.getElementById('liste-alertes').textContent;"
            )),
            "la liste d'alertes se charge",
        )
        print("3. Tableau de bord : statistiques et alertes affichées ✓ (WEB-03)")

        # 4. Stock + recherche (WEB-04).
        navigateur.executer(
            "document.querySelector('.barre-navigation button[data-vue=\"stock\"]').click();"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length;"
            ) == 2,
            "les 2 articles s'affichent",
        )
        navigateur.executer(
            "const c = document.getElementById('recherche-stock');"
            "c.value = 'sir'; c.dispatchEvent(new Event('input'));"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length;"
            ) == 1,
            "la recherche « sir » ne laisse qu'un article",
        )
        navigateur.executer(
            "const c = document.getElementById('recherche-stock');"
            "c.value = ''; c.dispatchEvent(new Event('input'));"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length;"
            ) == 2,
            "la liste revient à 2 articles",
        )
        print("4. Stock affiché, recherche fonctionnelle ✓ (WEB-04)")

        # 5. Caisse : ajouter, encaisser (WEB-05).
        navigateur.executer(
            "document.querySelector('[data-ajouter]').click();"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.getElementById('badge-panier').textContent;"
            ) == "1",
            "l'article s'ajoute au panier",
        )
        navigateur.executer(
            "document.querySelector('.barre-navigation button[data-vue=\"caisse\"]').click();"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-panier li').length;"
            ) == 1,
            "le panier affiche une ligne",
        )
        navigateur.executer("document.getElementById('bouton-encaisser').click();")
        attendre(
            lambda: "Vente enregistrée" in str(navigateur.executer(
                "return document.getElementById('toast').textContent;"
            )),
            "la vente est enregistrée (toast)",
        )
        attendre(
            lambda: navigateur.executer(
                "return document.getElementById('badge-panier').textContent;"
            ) == "0",
            "le panier se vide après encaissement",
        )
        print("5. Caisse : ajout, panier, encaissement ✓ (WEB-05)")

        # 6. Chat avec l'assistant (IA-05).
        navigateur.executer(
            "document.querySelector('.barre-navigation button[data-vue=\"chat\"]').click();"
        )
        navigateur.executer(
            "document.getElementById('champ-question').value = 'Avons-nous du paracétamol ?';"
            "document.getElementById('formulaire-chat').requestSubmit();"
        )
        attendre(
            lambda: "pas configuré" in str(navigateur.executer(
                "return document.querySelector('#historique-chat .message.reponse') ? "
                "document.querySelector('#historique-chat .message.reponse').textContent : '';"
            )),
            "l'assistant répond dans le navigateur",
        )
        print("6. Chat web : question → réponse ✓ (IA-05)")

        # 7. Temps réel : une vente faite ailleurs apparaît sans recharger (WEB-07).
        navigateur.executer(
            "document.querySelector('.barre-navigation button[data-vue=\"stock\"]').click();"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length;"
            ) == 2,
            "le stock s'affiche",
        )
        avant = navigateur.executer(
            "return document.querySelector('[data-stock]').textContent.trim();"
        )
        # Vente « ailleurs » (comme depuis le terminal) directement via l'API.
        jeton = sys.argv[3] if len(sys.argv) > 3 else None
        if jeton is None:
            reponse = httpx.post(
                ADRESSE_SERVEUR + "/api/auth/connexion",
                json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
                timeout=30,
            )
            jeton = reponse.json()["jeton"]
        httpx.post(
            ADRESSE_SERVEUR + "/api/ventes",
            headers={"Authorization": "Bearer " + jeton},
            json={"lignes": [{"medicament_id": 1, "quantite": 1}]},
            timeout=30,
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelector('[data-stock]').textContent.trim();"
            ) != str(avant),
            "le stock affiché se met à jour tout seul (polling 10 s)",
            essais=40,
            pause=0.5,
        )
        print(f"7. Temps réel : stock {avant} → mis à jour sans recharger ✓ (WEB-07)")

        # 8. Mise en page étroite : aucun défilement horizontal (WEB-06).
        deborde = navigateur.executer(
            "return document.documentElement.scrollWidth > window.innerWidth + 1;"
        )
        assert deborde is False, "La page déborde horizontalement à 360 px !"
        print("8. Mise en page 360 px : aucun débordement horizontal ✓ (WEB-06)")

        print("\n✅ Client web vérifié dans un vrai navigateur.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()
        geckodriver.terminate()
        geckodriver.wait(timeout=10)


def main() -> None:
    if len(sys.argv) not in (3, 4):
        print("Usage : python -m scripts.verifier_web <nom_utilisateur> <mot_de_passe> [jeton]")
        sys.exit(2)
    sys.exit(verifier(sys.argv[1], sys.argv[2]))


if __name__ == "__main__":
    main()
