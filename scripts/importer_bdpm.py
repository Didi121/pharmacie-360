"""Importe une sélection de médicaments depuis la base BDPM/ANSM (dossier Med/).

Usage (depuis la racine du projet) :
    python -m scripts.importer_bdpm [dossier_med] [nb_par_dci] [nb_max_total]

- nb_par_dci (défaut 1) : combien de spécialités garder par substance cherchée
- nb_max_total (défaut 0 = illimité) : nombre maximal de spécialités importées
  au total ; la sélection DCI vient d'abord, puis les autres médicaments
  commercialisés (ordre de la base)

Ce qui est extrait de la base publique :
- code        = code-barres CIP13 (unique, idéal pour le lecteur)
- nom         = dénomination officielle
- forme       = forme pharmaceutique (comprimé, pommade…)
- dosage      = dosage de la première substance active
- prix_vente  = prix TTC français converti en FCFA (1 EUR ≈ 655,957) — valeurs de TEST
- controle    = détecté automatiquement si la composition contient une substance
                contrôlée connue (morphine, tramadol, benzodiazépines…)

Idempotent : les codes CIP13 déjà présents sont ignorés.
"""
import csv
import sys
from pathlib import Path

from serveur.core import base_donnees, securite

# Substances actives connues comme contrôlées (stupéfiants / psychotropes).
SUBSTANCES_CONTROLEES = {
    "MORPHINE", "CODEINE", "CODÉINE", "TRAMADOL", "FENTANYL", "METHADONE",
    "BUPRENORPHINE", "OXYCODONE", "DIHYDROCODEINE", "METHYLPHENIDATE",
    "DIAZEPAM", "BROMAZEPAM", "ALPRAZOLAM", "CLORAZEPATE", "LORAZEPAM",
    "OXAZEPAM", "ZOLPIDEM", "ZOPICLONE", "PHENOBARBITAL", "DEXTROPROPOXYPHENE",
}

# DCI recherchées pour constituer la sélection de test (produits courants).
DCI_RECHERCHEES = {
    "PARACETAMOL", "IBUPROFENE", "AMOXICILLINE", "AMOXICILLINE TRIHYDRATE",
    "OMEPRAZOLE", "METFORMINE", "ATORVASTATINE", "AMLODIPINE", "LEVOTHYROXINE",
    "TRAMADOL", "MORPHINE", "CODEINE", "CODÉINE", "DIAZEPAM", "ZOLPIDEM",
    "CETIRIZINE", "LORATADINE", "PREDNISONE", "AZITHROMYCINE", "METRONIDAZOLE",
    "ASPIRINE", "ACIDE ACETYLSALICYLIQUE", "DICLOFENAC", "KETOPROFENE",
    "SALBUTAMOL", "FLUTICASONE", "AMLODIPINE BESYLATE", "RAMIPRIL", "VALSARTAN",
    "FUROSEMIDE", "SPIRONOLACTONE", "HYDROCORTISONE", "BETAMETHASONE",
    "CLOTRIMAZOLE", "ECONAZOLE", "DOXYCYCLINE", "CIPROFLOXACINE",
}

EURO_EN_FCFA = 655.957


def lire_tableau(chemin: Path, encodage: str) -> list[list[str]]:
    with chemin.open(encoding=encodage, errors="replace") as fichier:
        return [ligne for ligne in csv.reader(fichier, delimiter="\t") if ligne]


def prix_eur_vers_fcfa(texte: str) -> int | None:
    """Convertit « 25,36 » (EUR TTC) en unités mineures FCFA, ou None si absent."""
    texte = (texte or "").strip().replace(",", ".")
    if not texte:
        return None
    try:
        euros = float(texte)
    except ValueError:
        return None
    if euros <= 0:
        return None
    return round(euros * EURO_EN_FCFA)


def main() -> int:
    dossier = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Bureau" / "py" / "Med"
    if not dossier.is_dir():
        print(f"Dossier introuvable : {dossier}")
        return 2

    print(f"Lecture de {dossier} …")
    # CIS_bdpm : CIS → (dénomination, forme)
    specialites: dict[str, dict] = {}
    for ligne in lire_tableau(dossier / "CIS_bdpm.txt", "latin-1"):
        if len(ligne) < 8:
            continue
        specialites[ligne[0]] = {
            "nom": ligne[1].strip(),
            "forme": ligne[2].strip(),
            "voies": ligne[3].strip(),
            "etat_commercialisation": ligne[6].strip(),
            "surveillance": (ligne[11].strip().lower() if len(ligne) > 11 else ""),
        }

    # CIS_CIP : CIS → liste de (CIP13, prix TTC)
    presentations: dict[str, list[tuple[str, int | None]]] = {}
    for ligne in lire_tableau(dossier / "CIS_CIP_bdpm.txt", "utf-8"):
        if len(ligne) < 11:
            continue
        cis, cip13, prix = ligne[0], ligne[6].strip(), prix_eur_vers_fcfa(ligne[10])
        if cip13:
            presentations.setdefault(cis, []).append((cip13, prix))

    # CIS_COMPO : CIS → substances actives
    compositions: dict[str, list[tuple[str, str]]] = {}
    for ligne in lire_tableau(dossier / "CIS_COMPO_bdpm.txt", "latin-1"):
        if len(ligne) < 5 or ligne[6].strip() != "SA":
            continue
        compositions.setdefault(ligne[0], []).append((ligne[3].strip(), ligne[4].strip()))

    # Sélection : DCI d'abord, puis les autres spécialités commercialisées.
    selection: list[dict] = []
    reste: list[dict] = []
    vus: set[str] = set()
    for cis, specialite in specialites.items():
        substances = compositions.get(cis, [])
        if not substances or specialite["etat_commercialisation"] != "Commercialisée":
            continue
        codes = presentations.get(cis, [])
        code_avec_prix = next((c for c in codes if c[1]), None) or (codes[0] if codes else None)
        if code_avec_prix is None or code_avec_prix[0] in vus:
            continue
        vus.add(code_avec_prix[0])
        controles = [s[0] for s in substances if s[0].upper() in SUBSTANCES_CONTROLEES]
        entree = {
            "code": code_avec_prix[0],
            "nom": specialite["nom"],
            "forme": specialite["forme"],
            "dosage": substances[0][1],
            "prix_vente_min": code_avec_prix[1] or 0,
            "controle": bool(controles),
            "substances": [s[0] for s in substances[:3]],
        }
        if any(s[0].upper() in DCI_RECHERCHEES for s in substances):
            selection.append(entree)
        else:
            reste.append(entree)
    selection.extend(reste)

    nb_max = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    if nb_max:
        selection = selection[:nb_max]

    print(f"Sélection : {len(selection)} spécialités.")

    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        # Import en vrac : un seul INSERT par lot + une seule entrée d'audit
        # (ne pas polluer le journal avec des milliers d'entrées individuelles).
        existants = {
            ligne["code"] for ligne in conn.execute("SELECT code FROM medicaments").fetchall()
        }
        nouveaux = [
            (
                med["code"], med["nom"], med["dosage"], med["forme"], 0,
                med["prix_vente_min"], 20, 5, None, "", "", 1 if med["controle"] else 0,
                0, ", ".join(med["substances"])[:500],
            )
            for med in selection
            if med["code"] not in existants
        ]
        with base_donnees.transaction(conn):
            conn.executemany(
                """
                INSERT INTO medicaments
                    (code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock, seuil_alerte,
                     fournisseur_id, numero_lot, date_peremption, controle, tva_taux, dci)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                nouveaux,
            )
            securite.journaliser_sans_commit(
                conn, None, "import_bdpm",
                f"Import BDPM/ANSM : {len(nouveaux)} spécialité(s) ajoutée(s)",
            )
        controles = sum(1 for med in selection if med["controle"] and med["code"] not in existants)
        print(f"Importés : {len(nouveaux)} · déjà présents : {len(selection) - len(nouveaux)} · dont contrôlés : {controles}")
        total = conn.execute("SELECT COUNT(*) FROM medicaments").fetchone()[0]
        print(f"Total en base : {total}")
        if controles:
            print("Produits contrôlés détectés automatiquement depuis la composition ✓")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
