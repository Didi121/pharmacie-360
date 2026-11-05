#!/usr/bin/env python3
"""Capture avant/après de l'écran terminal « Produits » (chantier G, issue #17).

L'écran est monté avec un client API factice (aucun serveur, aucune donnée
réelle) et exporté en SVG par Textual, puis le SVG est rastérisé en PNG par
Firefox headless via geckodriver (même chaîne que capturer_sessions.py).

Usage : python scripts/capturer_champ_g_tui.py <prefixe_sortie>
  ex.   python scripts/capturer_champ_g_tui.py captures/tva-terminal-avant
"""
import base64
import subprocess
import sys
import time

import httpx

PORT = int(__import__("os").environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"


class ApiFactice:
    """Un client API factice : l'écran produits lit une liste vide."""

    async def sante(self) -> dict:
        return {"code": "XOF", "symbole": "FCFA", "divisions": 1}

    async def lister_medicaments(self, _recherche: str = "") -> list:
        return []

    def formater_prix(self, prix: int) -> str:
        return f"{prix} FCFA"


def attendre_geckodriver() -> None:
    for _ in range(240):
        try:
            if httpx.get(f"{BASE}/status", timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise AssertionError("geckodriver jamais prêt")


def svg_vers_png(svg: str, chemin: str) -> None:
    """Rastérise un SVG en PNG avec Firefox headless piloté par geckodriver."""
    try:
        httpx.get(f"{BASE}/status", timeout=3).raise_for_status()
    except httpx.HTTPError:
        subprocess.Popen(
            ["geckodriver", "--port", str(PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    attendre_geckodriver()
    reponse = httpx.post(
        f"{BASE}/session",
        json={"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": ["-headless"]}}}},
        timeout=120,
    )
    reponse.raise_for_status()
    session = reponse.json()["value"]["sessionId"]
    try:
        # Le SVG est servi en data: URL : pas de fichier intermédiaire.
        import urllib.parse
        data_url = "data:image/svg+xml;base64," + base64.b64encode(
            svg.encode("utf-8")
        ).decode("ascii")
        httpx.post(
            f"{BASE}/session/{session}/url", json={"url": data_url}, timeout=60
        ).raise_for_status()
        # Fenêtre ajustée au contenu (le SVG conserve ses proportions).
        httpx.post(
            f"{BASE}/session/{session}/window/rect",
            json={"width": 1280, "height": 900},
            timeout=30,
        ).raise_for_status()
        time.sleep(1.0)
        capture = httpx.get(f"{BASE}/session/{session}/screenshot", timeout=60)
        capture.raise_for_status()
        with open(chemin, "wb") as fichier:
            fichier.write(base64.b64decode(capture.json()["value"]))
        print(f"Capture enregistrée : {chemin}")
    finally:
        try:
            httpx.delete(f"{BASE}/session/{session}", timeout=30)
        except httpx.HTTPError:
            pass


def main() -> int:
    import asyncio

    from textual.geometry import Size

    from client_terminal.ecrans.produits import EcranProduits
    from client_terminal.main import PharmacieApp

    prefixe = sys.argv[1]
    svg_chemin = f"{prefixe}-produits.svg"
    png_chemin = f"{prefixe}-produits.png"

    async def scenario() -> str:
        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test(size=Size(100, 40)) as pilote:
            await pilote.app.push_screen(EcranProduits())
            await pilote.pause()
            return app.export_screenshot()

    svg = asyncio.run(scenario())
    with open(svg_chemin, "w", encoding="utf-8") as fichier:
        fichier.write(svg)
    print(f"SVG enregistré : {svg_chemin}")
    svg_vers_png(svg, png_chemin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
