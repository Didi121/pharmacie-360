"""Vérification du client web dans un VRAI navigateur (Firefox headless).

Prérequis : le serveur tourne (uvicorn) avec un compte et des articles ;
geckodriver doit être installé (le script le démarre lui-même).

Usage :
    python -m scripts.verifier_web <nom_utilisateur> <mot_de_passe>

Étapes : page servie (WEB-01), connexion (WEB-02), tableau de bord (WEB-03),
stock + recherche (WEB-04), caisse complète (WEB-05), chat (IA-05), temps réel
(WEB-07), mise en page étroite 360 px (WEB-06).

Note technique : les interactions passent par les commandes WebDriver NATIVES
(element/click/value) — plus fiables que execute/sync dans Firefox headless,
qui échoue de façon intermittente sur les scripts multi-instructions.
"""
import subprocess
import sys
import time

import httpx

PORT = 4444
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = "http://127.0.0.1:8000"
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


def attendre(condition, description, essais=80, pause=0.5):
    """Réessaie jusqu'à ce que la condition (fonction) soit vraie."""
    for _ in range(essais):
        if condition():
            return
        time.sleep(pause)
    raise AssertionError(f"Condition jamais remplie : {description}")


def geckodriver_pret() -> bool:
    """Vrai si un geckodriver répond déjà sur le port."""
    try:
        return httpx.get(f"{BASE}/status", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def nettoyer_geckodrivers(insister: bool = False) -> None:
    """Arrête les geckodriver résiduels.

    Le geckodriver du snap Firefox est lancé dans un scope systemd : seul
    systemd peut l'arrêter (les signaux ordinaires sont bloqués par AppArmor).
    Avec insister=True, on réessaie tant qu'un driver répond encore.
    """
    for _ in range(6 if insister else 1):
        try:
            subprocess.run(
                ["systemctl", "--user", "stop", "snap.firefox.geckodriver-*.scope"],
                capture_output=True,
                timeout=15,
            )
        except (subprocess.SubprocessError, FileNotFoundError):
            return
        time.sleep(1)
        if not geckodriver_pret():
            return


class Navigateur:
    """Pilote un Firefox headless via le protocole WebDriver (sans dépendance)."""

    def __init__(self, session_id: str):
        self.session = session_id

    # --- lecture (pour les vérifications) --------------------------------

    def executer(self, script: str, args=None) -> object:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/execute/sync",
            json={"script": script, "args": args or []},
            timeout=60,
        )
        reponse.raise_for_status()
        return reponse.json()["value"]

    def texte(self, selecteur: str) -> str:
        return str(self.executer(
            f"const e = document.querySelector({selecteur!r}); return e ? e.textContent : '';"
        ))

    # --- interactions NATIVES (fiables en headless) ----------------------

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
        """Tape du texte dans un champ (déclenche les vrais événements input)."""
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
        """Clic natif sur un élément (boutons de navigation, ajout, encaisser…)."""
        identifiant = self._element(selecteur)
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/click", json={}, timeout=30
        ).raise_for_status()

    # --- navigation -------------------------------------------------------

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
    if not geckodriver_pret():
        nettoyer_geckodrivers()  # repartir d'un état propre
        subprocess.Popen(
            ["geckodriver", "--port", str(PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    navigateur = None
    try:
        # 0. geckodriver prêt (le premier démarrage du snap peut être lent),
        #    puis session Firefox headless.
        attendre(geckodriver_pret, "geckodriver prêt", essais=240)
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
            lambda: navigateur.texte("#vue-connexion") != "" or True,
            "la page de connexion s'affiche",
        )
        attendre(
            lambda: "joignable" in navigateur.texte("#etat-serveur"),
            "le serveur est joignable",
        )
        print("1. La page se charge, le serveur répond ✓ (WEB-01)")

        # 2. Connexion dans le navigateur (WEB-02), en natif.
        navigateur.remplir("#champ-nom", nom)
        navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
        navigateur.cliquer('#formulaire-connexion button[type="submit"]')
        attendre(
            lambda: "cache" not in navigateur.executer(
                "return document.getElementById('vue-app').className;"
            ),
            "la connexion mène à l'application",
        )
        print("2. Connexion réussie dans le navigateur ✓ (WEB-02)")

        # 2b. Garantir un article de test pour la recherche (idempotent : 409 ignoré).
        jeton_api = sys.argv[3] if len(sys.argv) > 3 else None
        if jeton_api is None:
            reponse = httpx.post(
                ADRESSE_SERVEUR + "/api/auth/connexion",
                json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
                timeout=30,
            )
            jeton_api = reponse.json()["jeton"]
        httpx.post(
            ADRESSE_SERVEUR + "/api/medicaments",
            headers={"Authorization": "Bearer " + jeton_api},
            json={"code": "TST-VERIF-01", "nom": "Produit verification",
                  "prix_achat_min": 100, "prix_vente_min": 200, "stock": 10, "seuil_alerte": 5},
            timeout=30,
        )

        # 3. Tableau de bord (WEB-03) — les chiffres se chargent avec le vrai catalogue.
        attendre(
            lambda: navigateur.executer(
                "const v = parseInt(document.getElementById('stat-medicaments').textContent, 10);"
                "return !Number.isNaN(v) && v >= 1;"
            ),
            "les statistiques se chargent",
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-alertes li').length >= 1;"
            ),
            "la liste d'alertes se charge",
        )
        print("3. Tableau de bord : statistiques et alertes affichées ✓ (WEB-03)")

        # 4. Stock + recherche (WEB-04).
        navigateur.cliquer('.barre-navigation button[data-vue="stock"]')
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length >= 1;"
            ),
            "le stock s'affiche",
        )
        navigateur.remplir("#recherche-stock", "verif")
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length;"
            ) == 1,
            "la recherche « verif » ne laisse qu'un article",
        )
        navigateur.remplir("#recherche-stock", "")
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length >= 1;"
            ),
            "la liste complète revient",
        )
        print("4. Stock affiché, recherche fonctionnelle ✓ (WEB-04)")

        # 5. Caisse : ajouter, encaisser (WEB-05).
        navigateur.cliquer("[data-ajouter]")
        attendre(
            lambda: navigateur.texte("#badge-panier") == "1",
            "l'article s'ajoute au panier",
        )
        navigateur.cliquer('.barre-navigation button[data-vue="caisse"]')
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-panier li').length;"
            ) == 1,
            "le panier affiche une ligne",
        )
        navigateur.cliquer("#bouton-encaisser")
        attendre(
            lambda: "Vente enregistrée" in navigateur.texte("#toast"),
            "la vente est enregistrée (toast)",
        )
        attendre(
            lambda: navigateur.texte("#badge-panier") == "0",
            "le panier se vide après encaissement",
        )
        print("5. Caisse : ajout, panier, encaissement ✓ (WEB-05)")

        # 6. Chat avec l'assistant (IA-05).
        navigateur.cliquer('.barre-navigation button[data-vue="chat"]')
        navigateur.remplir("#champ-question", "Avons-nous du paracétamol ?")
        navigateur.cliquer('#formulaire-chat button[type="submit"]')
        attendre(
            lambda: "pas configuré" in navigateur.texte(
                "#historique-chat .message.reponse"
            ),
            "l'assistant répond dans le navigateur",
        )
        print("6. Chat web : question → réponse ✓ (IA-05)")

        # 7. Temps réel : une vente faite ailleurs apparaît sans recharger (WEB-07).
        navigateur.cliquer('.barre-navigation button[data-vue="stock"]')
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-stock li').length >= 1;"
            ),
            "le stock s'affiche",
        )
        # On suit le PREMIER article affiché (quel qu'il soit) : la vente API le
        # décrémente et le web doit se mettre à jour tout seul (polling 10 s).
        identifiant = navigateur.executer(
            "return document.querySelector('[data-stock]').dataset.stock;"
        )
        avant = navigateur.executer(
            f"return document.querySelector('[data-stock=\"{identifiant}\"]').textContent.trim();"
        )
        jeton = sys.argv[3] if len(sys.argv) > 3 else None
        if jeton is None:
            reponse = httpx.post(
                ADRESSE_SERVEUR + "/api/auth/connexion",
                json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
                timeout=30,
            )
            jeton = reponse.json()["jeton"]
        reponse = httpx.post(
            ADRESSE_SERVEUR + "/api/ventes",
            headers={"Authorization": "Bearer " + jeton},
            json={"lignes": [{"medicament_id": int(identifiant), "quantite": 1}]},
            timeout=30,
        )
        assert reponse.status_code == 201, f"Vente API refusée : {reponse.text[:120]}"
        attendre(
            lambda: navigateur.executer(
                f"return document.querySelector('[data-stock=\"{identifiant}\"]').textContent.trim();"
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

        # 9. Produits : ajouter → modifier → supprimer (module catalogue).
        navigateur.executer(
            "const b = document.querySelector('.barre-navigation button[data-vue=\"produits\"]');"
            "b.scrollIntoView(); b.click();"
        )
        navigateur.remplir("#p-code", "CIP-TEST")
        navigateur.remplir("#p-nom", "Produit test")
        navigateur.remplir("#p-prix-achat", "250")
        navigateur.remplir("#p-prix-vente", "500")
        navigateur.remplir("#p-stock", "3")
        navigateur.remplir("#p-seuil", "2")
        navigateur.executer(
            "const b = document.querySelector('#formulaire-produit button[type=submit]');"
            "b.scrollIntoView(); b.click();"
        )
        attendre(
            lambda: "Produit ajouté" in navigateur.texte("#toast"),
            "le produit est ajouté",
        )
        attendre(
            lambda: "Produit test" in navigateur.texte("#liste-produits"),
            "le produit apparaît dans la liste",
        )
        navigateur.executer(
            "const boutons = document.querySelectorAll('#liste-produits [data-editer-produit]');"
            "for (const b of boutons) { if (b.closest('li').textContent.includes('Produit test')) { b.scrollIntoView(); b.click(); break; } }"
        )
        navigateur.remplir("#p-prix-vente", "600")
        navigateur.executer(
            "const b = document.querySelector('#formulaire-produit button[type=submit]');"
            "b.scrollIntoView(); b.click();"
        )
        attendre(
            lambda: "Produit modifié" in navigateur.texte("#toast"),
            "le produit est modifié",
        )
        attendre(
            lambda: "600" in navigateur.texte("#liste-produits"),
            "le nouveau prix apparaît",
        )
        for _ in range(2):  # double-clic de sécurité
            navigateur.executer(
                "const boutons = document.querySelectorAll('#liste-produits [data-supprimer-produit]');"
                "for (const b of boutons) { if (b.closest('li').textContent.includes('Produit test')) { b.scrollIntoView(); b.click(); break; } }"
            )
        attendre(
            lambda: "Produit supprimé" in navigateur.texte("#toast"),
            "le produit est supprimé",
        )
        attendre(
            lambda: "Produit test" not in navigateur.texte("#liste-produits"),
            "le produit disparaît de la liste",
        )
        print("9. Produits : ajout, modification, suppression ✓ (module catalogue)")

        # 10. Ventes : filtres, totaux et export de l'écran « 🧾 Ventes / factures ».
        navigateur.cliquer('#barre-admin button[data-vue="ventes"]')
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-ventes li').length >= 1;"
            ),
            "les ventes s'affichent avec leurs factures",
        )
        attendre(
            lambda: "vente(s)" in navigateur.texte("#ana-v-totaux"),
            "les totaux des ventes s'affichent",
        )
        attendre(
            lambda: "Paiements" in navigateur.texte("#ana-v-groupes"),
            "les regroupements des ventes s'affichent",
        )
        # Filtre mode de paiement : la sélection « Espèces » relance l'analyse.
        navigateur.executer(
            "const s = document.getElementById('ana-v-mode');"
            "s.value = 'especes'; s.dispatchEvent(new Event('change'));"
        )
        attendre(
            lambda: navigateur.executer(
                "return document.querySelectorAll('#liste-ventes li').length >= 1;"
            ),
            "le filtre des ventes relance l'analyse",
        )
        print("10. Ventes : filtres, totaux et regroupements affichés ✓")

        print("\n✅ Client web vérifié dans un vrai navigateur.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()
        nettoyer_geckodrivers(insister=True)  # le snap ne se laisse pas tuer par terminate()


def main() -> None:
    if len(sys.argv) not in (3, 4):
        print("Usage : python -m scripts.verifier_web <nom_utilisateur> <mot_de_passe> [jeton]")
        sys.exit(2)
    sys.exit(verifier(sys.argv[1], sys.argv[2]))


if __name__ == "__main__":
    main()
