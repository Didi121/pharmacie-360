"""Configuration centrale de l'application.

Toutes les valeurs proviennent de variables d'environnement (chargées depuis le
fichier .env s'il existe) et disposent de valeurs par défaut raisonnables.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Charge le fichier .env du projet (les vraies variables d'environnement priment).
load_dotenv()

# Dossier du serveur : parent du dossier core/ (c'est-à-dire serveur/).
DOSSIER_SERVEUR = Path(__file__).resolve().parent.parent

# Fichier de la base de données. Toujours côté serveur, jamais versionné (git).
CHEMIN_BASE = Path(os.getenv("PHARMACIE_BASE", str(DOSSIER_SERVEUR / "data" / "pharmacie.db")))

# Dossier des copies SQLite (scripts/sauvegarde.sh et accès maintenance).
CHEMIN_SAUVEGARDES = Path(
    os.getenv(
        "PHARMACIE_SAUVEGARDES",
        str(DOSSIER_SERVEUR / "data" / "sauvegardes"),
    )
)

# Clé privée Ed25519 de l'officine (32 octets bruts, droits 0600). Sous
# serveur/data/, ignoré par git ; créée au premier usage (SA-09).
CHEMIN_CLE_OFFICINE = Path(
    os.getenv(
        "PHARMACIE_CLE_OFFICINE",
        str(DOSSIER_SERVEUR / "data" / "cles" / "officine.key"),
    )
).expanduser()

# --- Monnaie (voir plan-pharmacie.md §5) ---
# Les montants sont stockés en « unités mineures » entières.
# FCFA : 1 unité mineure = 1 FCFA (divisions = 1). Euro/dollar : 1 = 1 centime (divisions = 100).
CODE_MONNAIE = os.getenv("PHARMACIE_MONNAIE", "XOF")
SYMBOLE_MONNAIE = os.getenv("PHARMACIE_SYMBOLE_MONNAIE", "FCFA")
DIVISIONS_MONNAIE = int(os.getenv("PHARMACIE_DIVISIONS", "1"))

# --- Sécurité ---
# ⚠ En production, PHARMACIE_SECRET doit être défini dans .env (long et aléatoire).
SECRET = os.getenv("PHARMACIE_SECRET", "secret-de-developpement-a-changer")
DUREE_JETON_S = int(os.getenv("PHARMACIE_DUREE_JETON", "43200"))  # 12 heures
# Inactivité maximale d'une session (table `sessions`) : au-delà, le serveur
# refuse le jeton même si sa signature et son expiration sont encore valables.
DUREE_INACTIVITE_S = int(os.getenv("PHARMACIE_INACTIVITE", "900"))  # 15 minutes
COUT_BCRYPT = int(os.getenv("PHARMACIE_COUT_BCRYPT", "12"))

# --- Assistant IA (phase 5) ---
# « aucun » (défaut) : l'assistant répond qu'il n'est pas configuré.
# « ollama » : modèle local gratuit, les données restent sur la machine.
IA_FOURNISSEUR = os.getenv("PHARMACIE_IA_FOURNISSEUR", "aucun").lower()
IA_MODELE = os.getenv("PHARMACIE_IA_MODELE", "llama3.2")
IA_URL = os.getenv("PHARMACIE_IA_URL", "http://localhost:11434")

# --- Facturation interne (compteur local, pas de MECeF) ---
# Préfixes des numéros : facture F-AAAA-NNNNNNNNN, avoir A-AAAA-NNNNNNNNN.
# Facture : le masque exact est confirmé lors de l'immatriculation fiscale de
# l'établissement (API DGI non branchée pour l'instant).
FACTURE_PREFIXE = os.getenv("PHARMACIE_FACTURE_PREFIXE", "F")
AVOIR_PREFIXE = "A"

# --- Fiscalité ---
# Taux de TVA « en dedans » : les prix de vente sont TTC ; HT = TTC / (1 + taux).
# 0.18 = 18 % (taux en vigueur). 0 = activité non assujettie. Depuis le
# chantier G (issue #17), la facture applique UNIQUEMENT le taux saisi sur le
# produit : -1 = exonéré, seul un taux explicite (18, 5, …) est taxé ; le
# taux global ci-dessous n'est plus utilisé pour les produits sans taux
# (il sert encore à la migration des anciennes lignes de vente figées à 0).
TVA_TAUX = float(os.getenv("PHARMACIE_TVA", "0.18"))

# Le même taux de TVA en pour cent ENTIER (18 par défaut), pour calculer la TVA
# des factures fournisseurs sans jamais de flottant monétaire : TVA = arrondi au
# franc de HT × TVA_TAUX_POURCENT / 100.
TVA_TAUX_POURCENT = int(round(TVA_TAUX * 100))

# --- AIB (Acompte sur Impôt assis sur les Bénéfices, chantier K, issue #33) ---
# Sur les factures FOURNISSEURS (réception / entrée), l'AIB se calcule et se
# totalise. Les taux vivent ici, en pour cent ENTIERS, modifiables par variables
# d'environnement sans toucher à la logique (comme PHARMACIE_TVA) :
#   - PHARMACIE_AIB_MARCHANDISES_IFU (défaut 1) : 1 % du HT pour les marchandises
#     d'un fournisseur dont l'IFU est actif ;
#   - PHARMACIE_AIB_PRESTATIONS_IFU (défaut 3) : 3 % du HT pour les prestations
#     d'un fournisseur avec IFU (réservé à un usage futur, rien n'entre en stock) ;
#   - PHARMACIE_AIB_SANS_IFU (défaut 5) : 5 % du HT quand l'IFU est absent/désactivé.
# AIB = arrondi au franc de HT × taux / 100 (entiers FCFA, jamais de flottant).
AIB_MARCHANDISES_IFU_POURCENT = int(os.getenv("PHARMACIE_AIB_MARCHANDISES_IFU", "1"))
AIB_PRESTATIONS_IFU_POURCENT = int(os.getenv("PHARMACIE_AIB_PRESTATIONS_IFU", "3"))
AIB_SANS_IFU_POURCENT = int(os.getenv("PHARMACIE_AIB_SANS_IFU", "5"))

# Coefficient du prix public des médicaments : PPV = arrondi(achat × 1,31).
# Stocké en fraction entière (131 / 100) : jamais de flottant sur un montant.
COEFFICIENT_PRIX_PUBLIC_NUMERATEUR = 131
COEFFICIENT_PRIX_PUBLIC_DENOMINATEUR = 100

# --- Mode d'exécution ---
# « dev » (défaut) tolère le secret par défaut ; « prod » REFUSE de démarrer
# sans PHARMACIE_SECRET explicite (≥ 32 caractères).
MODE = os.getenv("PHARMACIE_MODE", "dev").lower()

# --- Console Super admin (SA-05, activation SA-09) ---
# URL de base de la console. Vide par défaut : ni activation ni remontée ne
# tente d'appel réseau ; la file locale garde les remontées. Pour une console
# distante, HTTPS est obligatoire (HTTP n'est accepté que sur loopback).
# Ce n'est pas un secret.
CONSOLE_URL = os.getenv("PHARMACIE_CONSOLE_URL", "").strip()

# --- Sécurité de la connexion ---
# Limite anti force-brute : nombre maximal d'échecs par compte/adresse, par fenêtre.
MAX_ECHECS_CONNEXION = int(os.getenv("PHARMACIE_MAX_ECHECS", "5"))
FENETRE_ECHECS_S = int(os.getenv("PHARMACIE_FENETRE_ECHECS", "900"))  # 15 minutes


def profil_monnaie() -> dict:
    """Le profil monnaie envoyé aux clients (via /api/sante) pour formater les prix."""
    return {
        "code": CODE_MONNAIE,
        "symbole": SYMBOLE_MONNAIE,
        "divisions": DIVISIONS_MONNAIE,
        "coefficient_prix_public": {
            "numerateur": COEFFICIENT_PRIX_PUBLIC_NUMERATEUR,
            "denominateur": COEFFICIENT_PRIX_PUBLIC_DENOMINATEUR,
        },
    }


def profil_fiscalite() -> dict:
    """Les taux fiscaux des factures fournisseurs (via /api/sante), en pour cent
    entiers : le web et le terminal peuvent afficher le taux applicable (l'AIB
    exact reste calculé CÔTÉ SERVEUR, jamais côté client)."""
    return {
        "tva_pourcent": TVA_TAUX_POURCENT,
        "aib_marchandises_ifu_pourcent": AIB_MARCHANDISES_IFU_POURCENT,
        "aib_prestations_ifu_pourcent": AIB_PRESTATIONS_IFU_POURCENT,
        "aib_sans_ifu_pourcent": AIB_SANS_IFU_POURCENT,
    }
