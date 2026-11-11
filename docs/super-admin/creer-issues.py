#!/usr/bin/env python3
"""Crée les labels, jalons et issues GitHub du chantier Super admin.

Le jeton de l'agent cloud (compte « cursor ») est en lecture seule :
``gh issue create`` répond 403 ``Resource not accessible by integration``.
Ce script est fait pour un compte qui a le droit d'écrire des issues
sur Didi121/pharmacie-360.

Depuis la racine du dépôt :

    python3 docs/super-admin/creer-issues.py --dry-run
    python3 docs/super-admin/creer-issues.py --ecrire

``--ecrire`` crée les issues (idempotent : un titre déjà présent est
réutilisé) puis remplace les repères ``ISSUE-SA-01`` … ``ISSUE-EPIC``
dans ``TICKETS.md``, ``PASSATION.md`` et ``suivi-progression.md``.

Ne pas lancer ``--ecrire`` avec un jeton en lecture seule : le script
s'arrête avant de modifier les fichiers.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
FICHIER_TICKETS = RACINE / "docs" / "super-admin" / "TICKETS.md"
FICHIERS_A_REMPLIR = (
    FICHIER_TICKETS,
    RACINE / "docs" / "super-admin" / "PASSATION.md",
    RACINE / "suivi-progression.md",
)

MILESTONES = {
    "A": (
        "Phase A — Officine autonome",
        "Identité, licence, santé, sauvegardes et file locale. "
        "La caisse marche sans console.",
    ),
    "B": (
        "Phase B — Console et remontée",
        "Console séparée, signatures, activation, envoi de la santé "
        "et de l'audit filtré, écran du parc.",
    ),
    "C": (
        "Phase C — Mises à jour",
        "Paquet signé, installation à l'heure de fermeture, "
        "sauvegarde et retour arrière.",
    ),
    "D": (
        "Phase D — Maintenance temporaire",
        "Accès ouvert par le pharmacien, expiration, journal des deux côtés.",
    ),
    "E": (
        "Phase E — Consentement",
        "Autorisation explicite ventes, clients ou prix. Refus par défaut.",
    ),
    "F": (
        "Phase F — Multi-clients",
        "Plusieurs officines isolées, sans passe-droit, suspension "
        "et opérateurs de la console.",
    ),
}

LABELS = (
    ("super-admin", "5319E7", "Chantier console Super admin multi-officines"),
    ("taille-S", "0E8A16", "Ticket petit : peu de fichiers"),
    ("taille-M", "FBCA04", "Ticket moyen : une tranche verticale"),
    ("taille-L", "D93F0B", "Ticket grand : protocole ou cycle complet"),
)


def phase_de(numero: int) -> str:
    if numero <= 5:
        return "A"
    if numero <= 12:
        return "B"
    if numero <= 15:
        return "C"
    if numero <= 17:
        return "D"
    if numero == 18:
        return "E"
    return "F"


def gh(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    resultat = subprocess.run(
        ["gh", *args],
        cwd=RACINE,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and resultat.returncode != 0:
        detail = (resultat.stderr or resultat.stdout or "").strip()
        raise SystemExit(detail or f"gh a échoué (code {resultat.returncode}).")
    return resultat


def depot() -> str:
    resultat = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    return resultat.stdout.strip()


def lire_tickets() -> list[dict]:
    texte = FICHIER_TICKETS.read_text(encoding="utf-8")
    morceaux = re.split(r"\n## (SA-\d+) — ", texte)
    tickets = []
    # morceaux[0] est le préambule, puis (id, corps) répété.
    for index in range(1, len(morceaux), 2):
        identifiant = morceaux[index]
        corps = morceaux[index + 1]
        titre = corps.split("\n", 1)[0].strip()
        numero = int(identifiant.split("-")[1])
        taille = re.search(r"\*\*Taille :\*\* ([SML])", corps)
        if not taille:
            raise SystemExit(f"Taille introuvable pour {identifiant}")
        depends = re.search(r"\*\*Dépend de :\*\* (.+)", corps)
        deps_brutes = depends.group(1).strip() if depends else "aucune"
        deps = re.findall(r"SA-\d+", deps_brutes)
        ancres = re.findall(r"PLAN-SUPER-ADMIN\.md#([a-z0-9-]+)", corps)

        def section(nom: str) -> str:
            match = re.search(
                rf"### {nom}\n\n(.*?)(?=\n### |\Z)",
                corps,
                flags=re.S,
            )
            if not match:
                raise SystemExit(f"Section « {nom} » introuvable pour {identifiant}")
            return match.group(1).strip()

        tickets.append(
            {
                "id": identifiant,
                "numero": numero,
                "titre": titre,
                "phase": phase_de(numero),
                "taille": taille.group(1),
                "deps": deps,
                "ancres": ancres,
                "objectif": section("Objectif"),
                "perimetre": section("Périmètre"),
                "criteres": section("Critères d'acceptation"),
                "tests": section("Tests à écrire d'abord"),
            }
        )
    if len(tickets) != 21:
        raise SystemExit(f"{len(tickets)} tickets lus, 21 attendus.")
    return tickets


def liens_plan(repo: str, branche: str, ancres: list[str]) -> str:
    base = f"https://github.com/{repo}/blob/{branche}/docs/super-admin/PLAN-SUPER-ADMIN.md"
    if not ancres:
        return f"[Plan Super admin]({base})"
    return " · ".join(f"[#{ancre}]({base}#{ancre})" for ancre in ancres)


def corps_ticket(ticket: dict, repo: str, branche: str, numeros: dict[str, int] | None) -> str:
    passage = (
        f"https://github.com/{repo}/blob/{branche}/docs/super-admin/PASSATION.md"
    )
    passage_main = f"https://github.com/{repo}/blob/main/docs/super-admin/PASSATION.md"
    fiche = (
        f"https://github.com/{repo}/blob/{branche}/docs/super-admin/TICKETS.md"
        f"#{ticket['id'].lower()}"
    )
    if not ticket["deps"]:
        dependances = "- Aucune. C'est un point de départ du graphe."
    else:
        lignes = []
        for dep in ticket["deps"]:
            if numeros and dep in numeros:
                numero = numeros[dep]
                url = f"https://github.com/{repo}/issues/{numero}"
                lignes.append(f"- Bloqué par [{dep}]({url}) (#{numero}).")
            else:
                lignes.append(f"- Bloqué par {dep}.")
        dependances = "\n".join(lignes)
    return f"""Ticket : {ticket['id']}

> **Avant de commencer :** lire [`docs/super-admin/PASSATION.md`]({passage}).
> Le même fichier sur `main` après fusion de la PR de plan : [`PASSATION.md`]({passage_main}).
> Un agent sans contexte de conversation s'y retrouve : six décisions non négociables, prochain ticket, une branche et une PR par issue, tests d'abord, `pytest` vert, ne pas merger.

Plan : {liens_plan(repo, branche, ticket['ancres'])}
Fiche : [`TICKETS.md` § {ticket['id']}]({fiche})

## Objectif

{ticket['objectif']}

## Périmètre

{ticket['perimetre']}

## Critères d'acceptation

{ticket['criteres']}

## Tests à écrire d'abord

{ticket['tests']}

## Dépendances

{dependances}

## Taille

{ticket['taille']} (S petit, M tranche verticale, L protocole ou cycle entier).

## Non-régression

`PHARMACIE_CONSOLE_URL` vide : aucune vente bloquée, aucun appel réseau imposé. Journal append-only, quatre rôles, `GET /api/sante` inchangé dans ses clés. `pytest` à la racine reste vert.
"""


def corps_epique(tickets: list[dict], repo: str, branche: str, numeros: dict[str, int]) -> str:
    passage = f"https://github.com/{repo}/blob/{branche}/docs/super-admin/PASSATION.md"
    lignes = []
    for ticket in tickets:
        numero = numeros[ticket["id"]]
        url = f"https://github.com/{repo}/issues/{numero}"
        lignes.append(
            f"- [ ] [{ticket['id']} — {ticket['titre']}]({url}) "
            f"(#{numero}, taille {ticket['taille']}, phase {ticket['phase']})"
        )
    liste = "\n".join(lignes)
    return f"""> **Avant de commencer :** lire [`docs/super-admin/PASSATION.md`]({passage}).
> C'est le point d'entrée pour un agent qui n'a pas le fil des sessions précédentes.

Plan : [`docs/super-admin/PLAN-SUPER-ADMIN.md`](https://github.com/{repo}/blob/{branche}/docs/super-admin/PLAN-SUPER-ADMIN.md)
Tickets : [`docs/super-admin/TICKETS.md`](https://github.com/{repo}/blob/{branche}/docs/super-admin/TICKETS.md)

## Décisions non négociables

1. Chaque officine garde son serveur local (hors ligne). La console est séparée et ne porte pas la caisse.
2. Le Super admin voit le technique et l'audit en lecture seule. Pas les ventes, patients ni prix détaillés sans accord du pharmacien.
3. Mises à jour publiées par la console, installées à la fermeture, sauvegarde avant, retour arrière si échec.
4. Maintenance à distance seulement si le pharmacien ouvre un accès temporaire, tracé dans le journal de l'officine.
5. Licences dès maintenant (clé, expiration, suspension). Facturation plus tard.
6. La pharmacie de Sambo est un client comme les autres.

## Ordre

La prochaine tâche est la **première issue ouverte et non bloquée** de cette liste.

{liste}
"""


def assurer_labels() -> None:
    existants = {
        item["name"]
        for item in json.loads(gh("label", "list", "--limit", "200", "--json", "name").stdout)
    }
    for nom, couleur, description in LABELS:
        if nom in existants:
            continue
        gh("label", "create", nom, "--color", couleur, "--description", description)


def assurer_jalons(repo: str) -> None:
    bruts = gh("api", f"repos/{repo}/milestones?state=all&per_page=100").stdout
    titres = {item["title"] for item in json.loads(bruts)}
    for titre, description in MILESTONES.values():
        if titre in titres:
            continue
        gh(
            "api",
            "--method",
            "POST",
            f"repos/{repo}/milestones",
            "-f",
            f"title={titre}",
            "-f",
            f"description={description}",
            "-f",
            "state=open",
        )


def issues_existantes() -> dict[str, int]:
    """Associe SA-xx (ou EPIC) au numéro si le corps porte le repère prévu."""
    bruts = gh(
        "issue",
        "list",
        "--state",
        "all",
        "--limit",
        "200",
        "--json",
        "number,body",
    )
    trouves: dict[str, int] = {}
    for item in json.loads(bruts.stdout):
        corps = item.get("body") or ""
        match = re.search(r"Ticket : (SA-\d+)", corps)
        if match:
            trouves[match.group(1)] = int(item["number"])
        if corps.startswith("Épique : super-admin"):
            trouves["EPIC"] = int(item["number"])
    return trouves


def ecrire_corps(contenu: str) -> str:
    temporaire = tempfile.NamedTemporaryFile(
        "w", suffix=".md", delete=False, encoding="utf-8"
    )
    temporaire.write(contenu)
    temporaire.close()
    return temporaire.name


def creer_ou_reutiliser(
    ticket: dict,
    repo: str,
    branche: str,
    deja: dict[str, int],
) -> int:
    if ticket["id"] in deja:
        return deja[ticket["id"]]
    chemin = ecrire_corps(corps_ticket(ticket, repo, branche, numeros=None))
    phase = MILESTONES[ticket["phase"]][0]
    resultat = gh(
        "issue",
        "create",
        "--title",
        ticket["titre"],
        "--body-file",
        chemin,
        "--label",
        "super-admin",
        "--label",
        f"taille-{ticket['taille']}",
        "--milestone",
        phase,
    )
    url = resultat.stdout.strip().splitlines()[-1]
    numero = int(url.rstrip("/").split("/")[-1])
    return numero


def mettre_a_jour_corps(
    numero: int,
    contenu: str,
    deps_numeros: list[int],
) -> None:
    chemin = ecrire_corps(contenu)
    commande = ["issue", "edit", str(numero), "--body-file", chemin]
    for dep in deps_numeros:
        commande.extend(["--add-blocked-by", str(dep)])
    gh(*commande)


def remplacer_reperes(numeros: dict[str, int], epic: int, repo: str) -> None:
    remplacements = {
        f"ISSUE-{identifiant}": f"[#{numero}](https://github.com/{repo}/issues/{numero})"
        for identifiant, numero in numeros.items()
    }
    remplacements["ISSUE-EPIC"] = f"[#{epic}](https://github.com/{repo}/issues/{epic})"
    for chemin in FICHIERS_A_REMPLIR:
        texte = chemin.read_text(encoding="utf-8")
        for ancien, nouveau in remplacements.items():
            texte = texte.replace(ancien, nouveau)
        chemin.write_text(texte, encoding="utf-8")


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument(
        "--dry-run",
        action="store_true",
        help="Affiche les 21 tickets sans appeler GitHub en écriture.",
    )
    analyseur.add_argument(
        "--ecrire",
        action="store_true",
        help="Crée les issues et écrit les numéros dans les fichiers markdown.",
    )
    args = analyseur.parse_args()
    if args.dry_run == args.ecrire:
        raise SystemExit("Choisir exactement une option : --dry-run ou --ecrire.")

    tickets = lire_tickets()
    if args.dry_run:
        for ticket in tickets:
            print(
                f"{ticket['id']}  {ticket['taille']}  phase {ticket['phase']}  "
                f"deps={','.join(ticket['deps']) or '-'}  {ticket['titre']}"
            )
        print(f"{len(tickets)} tickets.")
        return

    repo = depot()
    branche = subprocess.check_output(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=RACINE, text=True
    ).strip()
    assurer_labels()
    assurer_jalons(repo)
    deja = issues_existantes()
    numeros: dict[str, int] = {}
    for ticket in tickets:
        numeros[ticket["id"]] = creer_ou_reutiliser(ticket, repo, branche, deja)
        print(f"{ticket['id']} -> #{numeros[ticket['id']]}")

    for ticket in tickets:
        deps_numeros = [numeros[dep] for dep in ticket["deps"]]
        mettre_a_jour_corps(
            numeros[ticket["id"]],
            corps_ticket(ticket, repo, branche, numeros),
            deps_numeros,
        )

    if "EPIC" in deja:
        epic = deja["EPIC"]
    else:
        chemin = ecrire_corps(
            "Épique : super-admin\n\n" + corps_epique(tickets, repo, branche, numeros)
        )
        resultat = gh(
            "issue",
            "create",
            "--title",
            "Super admin multi-officines",
            "--body-file",
            chemin,
            "--label",
            "super-admin",
        )
        epic = int(resultat.stdout.strip().splitlines()[-1].rstrip("/").split("/")[-1])
    print(f"EPIC -> #{epic}")
    remplacer_reperes(numeros, epic, repo)


if __name__ == "__main__":
    main()
