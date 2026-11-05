#!/usr/bin/env python3
"""Amorce une base temporaire pour les captures : un pharmacien + des articles.

Usage : PHARMACIE_BASE=<chemin.db> python scripts/amorcer_capture.py
"""
import os

from serveur.core import base_donnees, securite, stock

CHEMIN = os.environ["PHARMACIE_BASE"]
base_donnees.initialiser_base()
conn = base_donnees.connexion()
try:
    pharmacien = securite.creer_utilisateur(conn, "dr.capture", "capture12345", "pharmacien")
    paracetamol = stock.ajouter_medicament(
        conn, code="CAP-PARA", nom="Paracétamol 500 mg", dosage="500 mg",
        forme="comprimé", prix_achat_min=150, prix_vente_min=300, stock=10,
        seuil_alerte=5, utilisateur_id=pharmacien,
    )
    # Un lot à ~150 jours de péremption : visible sur le tableau de bord
    # « 180 jours », pas dans l'ancien affichage « 90 jours ».
    stock.reapprovisionner(
        conn, paracetamol, 4, numero_lot="LOT-150J",
        date_peremption="2027-04-01", utilisateur_id=pharmacien,
    )
    print("Base amorcée :", CHEMIN)
finally:
    conn.close()
