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
- prix_achat et prix_vente = 0 (jamais le prix public français)
- stock       = 0 (rien n'est entré tant qu'une réception réelle n'a pas eu lieu)
- tva_taux    = -1 (médicament exonéré ; seul un taux saisi ensuite est taxé)
- liste       = « stupéfiants » si la composition contient une substance
                contrôlée connue (morphine, tramadol, benzodiazépines…),
                sinon la valeur par défaut décidée par l'utilisateur
                (base_donnees.LISTE_PAR_DEFAUT_IMPORT — chantier F, issue #16)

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

def lire_tableau(chemin: Path, encodage: str) -> list[list[str]]:
    with chemin.open(encoding=encodage, errors="replace") as fichier:
        return [ligne for ligne in csv.reader(fichier, delimiter="\t") if ligne]


def est_controlee(substance: str) -> bool:
    """Vrai si la substance est dans la liste courte des produits contrôlés."""
    return substance.upper() in SUBSTANCES_CONTROLEES


def ligne_import(med: dict) -> tuple:
    """Une ligne SQL : stock 0, aucun prix, TVA exonérée.

    Le prix français de la BDPM n'est pas un prix du Bénin. Le stock n'entre
    qu'avec une réception réelle. -1 signifie exonéré, pas « appliquer 18 % ».
    Chantier F : la liste vaut « stupéfiants » si la composition contient une
    substance contrôlée connue, sinon la valeur par défaut décidée par
    l'utilisateur (base_donnees.LISTE_PAR_DEFAUT_IMPORT).
    """
    liste = "stupéfiants" if med["controle"] else base_donnees.LISTE_PAR_DEFAUT_IMPORT
    return (
        med["code"], med["nom"], med["dosage"], med["forme"],
        0, 0, 0, 5, None, "", "",
        liste,
        -1, ", ".join(med["substances"])[:500],
    )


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

    # CIS_CIP : CIS → codes CIP13 (le prix français n'est pas repris)
    presentations: dict[str, list[str]] = {}
    for ligne in lire_tableau(dossier / "CIS_CIP_bdpm.txt", "utf-8"):
        if len(ligne) < 11:
            continue
        cis, cip13 = ligne[0], ligne[6].strip()
        if cip13:
            presentations.setdefault(cis, []).append(cip13)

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
        if not codes or codes[0] in vus:
            continue
        vus.add(codes[0])
        controles = [s[0] for s in substances if est_controlee(s[0])]
        entree = {
            "code": codes[0],
            "nom": specialite["nom"],
            "forme": specialite["forme"],
            "dosage": substances[0][1],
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
            ligne_import(med)
            for med in selection
            if med["code"] not in existants
        ]
        with base_donnees.transaction(conn):
            conn.executemany(
                """
                INSERT INTO medicaments
                    (code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock, seuil_alerte,
                     fournisseur_id, numero_lot, date_peremption, liste, tva_taux, dci)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                nouveaux,
            )
            securite.journaliser_sans_commit(
                conn, None, "import_bdpm",
                f"Import BDPM/ANSM : {len(nouveaux)} spécialité(s) ajoutée(s)",
            )
        controles = sum(1 for med in selection if med["controle"] and med["code"] not in existants)
        print(f"Importés : {len(nouveaux)} · déjà présents : {len(selection) - len(nouveaux)} · dont stupéfiants : {controles}")
        total = conn.execute("SELECT COUNT(*) FROM medicaments").fetchone()[0]
        print(f"Total en base : {total}")
        if controles:
            print("Stupéfiants détectés automatiquement depuis la composition ✓")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
