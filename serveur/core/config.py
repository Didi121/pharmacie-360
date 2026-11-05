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
# 0.18 = 18 % (taux en vigueur). 0 = activité non assujettie. Chaque produit peut
# le surcharger (champ tva_taux, 0 = taux global).
TVA_TAUX = float(os.getenv("PHARMACIE_TVA", "0.18"))

# Coefficient du prix public des médicaments : PPV = arrondi(achat × 1,31).
# Stocké en fraction entière (131 / 100) : jamais de flottant sur un montant.
COEFFICIENT_PRIX_PUBLIC_NUMERATEUR = 131
COEFFICIENT_PRIX_PUBLIC_DENOMINATEUR = 100

# --- Mode d'exécution ---
# « dev » (défaut) tolère le secret par défaut ; « prod » REFUSE de démarrer
# sans PHARMACIE_SECRET explicite (≥ 32 caractères).
MODE = os.getenv("PHARMACIE_MODE", "dev").lower()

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
