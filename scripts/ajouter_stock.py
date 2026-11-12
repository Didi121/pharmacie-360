"""Prépare une base de démonstration : prix simulés et stock, en une transaction.

Usage (depuis la racine du projet) :
    python -m scripts.ajouter_stock                  # simulation, n'écrit rien
    python -m scripts.ajouter_stock --appliquer      # écrit réellement
    python -m scripts.ajouter_stock --prix-simulation --sans-stock --appliquer
    python -m scripts.ajouter_stock --quantite 20 --lot LOT-DEMO \
        --peremption 2029-12-31 --appliquer

Par défaut, seuls les articles qui ont un **prix de vente > 0** reçoivent du
stock : sans prix, la vente est refusée (« n'a pas de prix de vente »).
L'option --tous ajoute aussi du stock aux articles sans prix (ils resteront
invendables tant qu'un prix n'aura pas été saisi).

--prix-simulation donne un prix de vente déterministe aux articles qui n'en
ont pas (et un prix d'achat à ceux qui n'en ont pas, calculé avec le
coefficient 1,31 de l'application). Tous les articles deviennent donc
éligibles au stock. --sans-stock limite l'ajout aux articles dont le stock
total est nul : pratique pour compléter une base déjà partiellement servie.

La péremption doit être à plus de 30 jours : un lot à 30 jours ou moins de sa
péremption ne peut pas être vendu (règle FEFO de sortie de stock).

Chaque exécution AJOUTE la quantité demandée (elle ne remplace pas le stock).
Le journal reçoit une ligne pour les prix et une pour le stock (avant/après).
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from serveur.core import base_donnees, config, horloge, securite, stock

QUANTITE_DEFAUT = 50
LOT_DEFAUT = "STOCK-DEMO"
PEREMPTION_DEFAUT = "2028-12-31"


def verifier_parametres(quantite: int, numero_lot: str, date_peremption: str) -> str:
    """Vérifie les paramètres et renvoie la date de péremption normalisée."""
    if isinstance(quantite, bool) or not isinstance(quantite, int) or quantite <= 0:
        raise ValueError("La quantité doit être un entier strictement positif.")
    if not str(numero_lot).strip():
        raise ValueError("Le numéro de lot est obligatoire.")
    try:
        peremption = datetime.strptime(str(date_peremption).strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("La péremption doit être au format AAAA-MM-JJ.") from exc
    seuil = horloge.date_porto_novo()
    seuil = date.fromisoformat(seuil) + timedelta(days=stock.SEUIL_SORTIE_JOURS)
    if peremption <= seuil:
        raise ValueError(
            f"La péremption doit être après le {seuil.isoformat()} : "
            f"un lot à {stock.SEUIL_SORTIE_JOURS} jours ou moins de sa "
            "péremption ne peut pas être vendu."
        )
    return peremption.isoformat()


def _prix_vente_simulation(medicament_id: int, forme: str) -> int:
    """Un prix de vente de démonstration, déterministe et plausible par forme.

    Le prix dépend de l'identifiant (donc il ne change pas d'une exécution à
    l'autre) et de la forme galénique : les injectables/perfusions sont plus
    chers que les comprimés. Ce n'est PAS un prix réel : seulement une donnée
    de simulation pour les écrans et les ventes de démonstration.
    """
    forme = str(forme or "").lower()
    if any(mot in forme for mot in ("perfusion", "injectable", "stylo", "flacon")):
        minimum, maximum = 5_000, 50_000
    elif any(mot in forme for mot in ("comprimé", "gélule", "capsule")):
        minimum, maximum = 500, 10_000
    elif any(mot in forme for mot in ("sirop", "buvable")):
        minimum, maximum = 1_000, 5_000
    elif any(mot in forme for mot in ("crème", "gel", "pommade", "collyre")):
        minimum, maximum = 1_000, 5_000
    else:
        minimum, maximum = 1_000, 10_000
    pas = 50
    paliers = (maximum - minimum) // pas
    return minimum + ((medicament_id * 7_919) % (paliers + 1)) * pas


def _prix_achat_simulation(prix_vente: int) -> int:
    """Le prix d'achat correspondant (coefficient 1,31 de l'application)."""
    return max(1, (prix_vente * 100 + 65) // 131)


def renseigner_prix_simulation(
    conn: sqlite3.Connection,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Renseigne les prix manquants, SANS valider la transaction de l'appelant.

    - prix de vente absent (0) → prix de simulation selon la forme ;
    - prix d'achat absent (0) → prix de vente / 1,31 (marge de l'application).

    Les articles qui ont déjà les deux prix ne sont pas touchés.
    """
    articles = conn.execute(
        "SELECT id, forme, prix_achat_min, prix_vente_min FROM medicaments"
    ).fetchall()
    prix_vente = prix_achat = 0
    for article in articles:
        vente = article["prix_vente_min"]
        achat = article["prix_achat_min"]
        if vente <= 0:
            vente = _prix_vente_simulation(article["id"], article["forme"])
            prix_vente += 1
        if achat <= 0:
            achat = _prix_achat_simulation(vente)
            prix_achat += 1
        if vente == article["prix_vente_min"] and achat == article["prix_achat_min"]:
            continue
        conn.execute(
            "UPDATE medicaments SET prix_achat_min = ?, prix_vente_min = ?, "
            "modifie_le = datetime('now') WHERE id = ?",
            (achat, vente, article["id"]),
        )
    if prix_vente or prix_achat:
        securite.journaliser_sans_commit(
            conn,
            utilisateur_id,
            "modification_medicament",
            f"Prix de simulation : {prix_vente} prix de vente et "
            f"{prix_achat} prix d'achat renseignés",
        )
    return {"prix_vente": prix_vente, "prix_achat": prix_achat}


def _conditions_selection(
    *,
    tous: bool,
    sans_stock: bool,
    prix_simulation: bool,
) -> str:
    """La clause WHERE commune au comptage et à l'ajout de stock."""
    conditions: list[str] = []
    if not tous and not prix_simulation:
        conditions.append("m.prix_vente_min > 0")
    if sans_stock:
        conditions.append(
            "NOT EXISTS (SELECT 1 FROM lots l "
            "WHERE l.medicament_id = m.id AND l.quantite > 0)"
        )
    return (" WHERE " + " AND ".join(conditions)) if conditions else ""


def compter_articles(
    conn: sqlite3.Connection,
    *,
    tous: bool = False,
    sans_stock: bool = False,
    prix_simulation: bool = False,
) -> int:
    """Le nombre d'articles qui recevraient du stock selon les options."""
    condition = _conditions_selection(
        tous=tous, sans_stock=sans_stock, prix_simulation=prix_simulation
    )
    return conn.execute(
        f"SELECT COUNT(*) AS nombre FROM medicaments m{condition}"
    ).fetchone()["nombre"]


def ajouter_stock(
    conn: sqlite3.Connection,
    quantite: int,
    numero_lot: str,
    date_peremption: str,
    *,
    tous: bool = False,
    sans_stock: bool = False,
    prix_simulation: bool = False,
    utilisateur_id: int | None = None,
) -> dict:
    """Ajoute le stock à chaque article concerné et renvoie le résumé.

    Les articles déjà servis par un lot au même numéro et à la même péremption
    sont complétés (pas dupliqués). Les prix manquants sont éventuellement
    renseignés avant la sélection, dans la même transaction. Le journal reçoit
    une ligne pour les prix et une pour le stock.
    """
    peremption = verifier_parametres(quantite, numero_lot, date_peremption)
    lot = str(numero_lot).strip()
    with base_donnees.transaction(conn, immediate=True):
        if utilisateur_id is None:
            auteur = conn.execute(
                "SELECT id FROM utilisateurs "
                "WHERE role = 'pharmacien' AND actif = 1 ORDER BY id LIMIT 1"
            ).fetchone()
            utilisateur_id = auteur["id"] if auteur else None
        prix = (
            renseigner_prix_simulation(conn, utilisateur_id=utilisateur_id)
            if prix_simulation
            else {"prix_vente": 0, "prix_achat": 0}
        )
        condition = _conditions_selection(
            tous=tous, sans_stock=sans_stock, prix_simulation=prix_simulation
        )
        articles = conn.execute(
            f"SELECT m.id, m.prix_achat_min FROM medicaments m{condition} ORDER BY m.id"
        ).fetchall()
        stock_avant = conn.execute(
            "SELECT COALESCE(SUM(quantite), 0) AS total FROM lots"
        ).fetchone()["total"]
        for article in articles:
            conn.execute(
                """
                INSERT INTO lots
                    (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (medicament_id, numero_lot, date_peremption)
                DO UPDATE SET quantite = quantite + excluded.quantite
                """,
                (article["id"], lot, peremption, quantite, article["prix_achat_min"]),
            )
        stock_apres = stock_avant + quantite * len(articles)
        if articles:
            securite.journaliser_sans_commit(
                conn,
                utilisateur_id,
                "reapprovisionnement",
                f"Stock de démonstration : +{quantite} × {len(articles)} article(s) "
                f"(lot {lot}, péremption {peremption})",
                avant=stock_avant,
                apres=stock_apres,
            )
    return {
        "articles": len(articles),
        "quantite_ajoutee": quantite * len(articles),
        "stock_avant": stock_avant,
        "stock_apres": stock_apres,
        "lot": lot,
        "peremption": peremption,
        "prix_vente": prix["prix_vente"],
        "prix_achat": prix["prix_achat"],
    }


def main() -> int:
    analyseur = argparse.ArgumentParser(
        description="Prépare une base de démonstration : prix simulés et stock."
    )
    analyseur.add_argument("--quantite", type=int, default=QUANTITE_DEFAUT)
    analyseur.add_argument("--lot", default=LOT_DEFAUT)
    analyseur.add_argument("--peremption", default=PEREMPTION_DEFAUT)
    analyseur.add_argument(
        "--tous", action="store_true",
        help="Inclure aussi les articles sans prix de vente (invendables).",
    )
    analyseur.add_argument(
        "--sans-stock", action="store_true",
        help="N'ajouter du stock qu'aux articles dont le stock total est nul.",
    )
    analyseur.add_argument(
        "--prix-simulation", action="store_true",
        help="Renseigner les prix manquants (vente puis achat) avant le stock.",
    )
    analyseur.add_argument(
        "--appliquer", action="store_true",
        help="Écrit réellement ; sans cette option, affiche seulement le résumé.",
    )
    analyseur.add_argument(
        "--base", type=Path, default=None,
        help="Chemin de la base (défaut : celle de la configuration).",
    )
    options = analyseur.parse_args()

    try:
        peremption = verifier_parametres(
            options.quantite, options.lot, options.peremption
        )
    except ValueError as exc:
        print(f"Erreur : {exc}")
        return 2

    chemin = options.base or config.CHEMIN_BASE
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        nombre = compter_articles(
            conn,
            tous=options.tous,
            sans_stock=options.sans_stock,
            prix_simulation=options.prix_simulation,
        )
        if not options.appliquer:
            print(
                f"Simulation : {nombre} article(s) recevraient +{options.quantite} "
                f"(lot {options.lot.strip()}, péremption {peremption})."
            )
            if options.prix_simulation:
                manquants = conn.execute(
                    "SELECT COUNT(*) AS n FROM medicaments WHERE prix_vente_min <= 0"
                ).fetchone()["n"]
                sans_achat = conn.execute(
                    "SELECT COUNT(*) AS n FROM medicaments WHERE prix_achat_min <= 0"
                ).fetchone()["n"]
                print(
                    f"Prix de simulation : {manquants} prix de vente et "
                    f"{sans_achat} prix d'achat seraient renseignés."
                )
            print("Aucune écriture. Relancez avec --appliquer pour valider.")
            return 0
        resultat = ajouter_stock(
            conn, options.quantite, options.lot, peremption,
            tous=options.tous,
            sans_stock=options.sans_stock,
            prix_simulation=options.prix_simulation,
        )
        if resultat["prix_vente"] or resultat["prix_achat"]:
            print(
                f"Prix renseignés : {resultat['prix_vente']} prix de vente, "
                f"{resultat['prix_achat']} prix d'achat."
            )
        print(
            f"Stock ajouté : +{resultat['quantite_ajoutee']} unité(s) sur "
            f"{resultat['articles']} article(s) "
            f"(lot {resultat['lot']}, péremption {resultat['peremption']})."
        )
        print(
            f"Stock total : {resultat['stock_avant']} → {resultat['stock_apres']}."
        )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
