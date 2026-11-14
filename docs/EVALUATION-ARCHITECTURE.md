# Évaluation de l'architecture — Pharmacie 360

> Synthèse de relecture (novembre 2026) : le socle est-il **solide** pour une
> officine locale (un serveur, quelques postes) ? Ce document fixe le verdict
> et les plafonds connus pour ne pas sur-vendre le produit.

**En bref : oui, l'architecture est solide pour une officine locale.** Elle est
cohérente avec l'objectif « simple, légère, robuste ». Ce n'est pas une
plateforme cloud multi-milliers de clients sans refonte, et ce n'est pas le but
du projet.

---

## Ce qui tient bien

### Découpage client–serveur

Le principe « un cerveau, plusieurs écrans » est appliqué de façon cohérente :

- Le **terminal** ne parle qu'en HTTP (`client_terminal/api_client.py`), sans SQLite local.
- Toute la logique sensible passe par **`serveur/api/` → `serveur/core/`**.
- Le **web** reste une fine couche `fetch` au-dessus de la même API.

Ça évite les stocks divergents entre PC et téléphone, et limite la surface
d'attaque (pas de base éparpillée sur les postes).

### Cœur métier testable

`serveur/core/` ne dépend ni de FastAPI ni de Textual. Les tests portent surtout
sur le métier (centaines de cas), ce qui stabilise les évolutions (TVA,
registre, commandes, etc.).

Les montants en **entiers**, les **transactions** explicites (`BEGIN IMMEDIATE`
pour les ventes concurrentes), **WAL + FK**, **migrations versionnées**
(`PRAGMA user_version`) et le **journal append-only** sont des choix adaptés à
une caisse où l'intégrité des données compte plus que la mode technique.

### Sécurité au bon endroit

- Validation **Pydantic** à l'entrée API.
- **JWT + table `sessions`** (révocation, inactivité, compte désactivé).
- **Permissions** au-delà des rôles (modules + opérations).
- Console **séparée** (`console/` n'importe pas `serveur`, base et secret
  distincts) : bonne séparation « caisse terrain » / « opérateur licences & parc ».

### Extensibilité maîtrisée

- L'**assistant** passe par `serveur/services/` avec **liste blanche** de
  contexte (pas de prix / pas d'historique ventes par défaut).
- **Remontées** et **mises à jour signées** sont modélisées sans fusionner la
  console dans la caisse.

Le plan documente aussi les risques et les réponses (section risques de
`plan-pharmacie.md`), ce qui est le signe d'une architecture réfléchie, pas
accidentelle.

---

## Limites connues (pas des failles, des plafonds)

| Plafond | Impact réel | Verdict |
|--------|-------------|---------|
| **SQLite + un processus serveur** | Très bien pour **une pharmacie**, ~**10–20** utilisateurs simultanés (déjà noté dans le plan) | Adapté au périmètre |
| **Gros modules `core/`** (`stock.py` ~1000 lignes, `securite.py` ~800) | Maintenabilité à surveiller (découpage futur en sous-domaines) | Dette de **lisibilité**, pas de fondation |
| **`httpx` dans 3 fichiers `core/`** (`activation`, `file_remontee`, `mise_a_jour`) | Légère entorse au « core 100 % pur » | Acceptable ; idéalement des adaptateurs `services/` ou `infrastructure/` un jour |
| **Web monolithique** (HTML/CSS/JS sans framework) | Moins structuré qu'un SPA, mais léger et rapide | Bon compromis pour mobile en officine |
| **Hors périmètre** (MECeF, multi-langue, réseau national de pharmacies) | Nécessiterait d'autres briques (facturation normée, éventuellement autre SGBD) | Hors cible actuelle |

Pour une **chaîne de pharmacies** ou un **SaaS centralisé**, il faudrait
repenser le stockage (PostgreSQL, tenancy, HA) et souvent extraire la console /
le parc en vrai backend multi-officines — ce n'est pas ce que l'architecture
actuelle prétend faire.

---

## Jugement global

```mermaid
flowchart TB
  subgraph clients [Clients]
    T[Terminal Textual]
    W[Web mobile]
  end
  subgraph serveur [Serveur unique]
    API[FastAPI routes + Pydantic]
    CORE[core métier pur]
    DB[(SQLite WAL)]
    SVC[services IA / intégrations]
  end
  subgraph distant [Optionnel]
    CON[Console séparée]
  end
  T --> API
  W --> API
  API --> CORE
  CORE --> DB
  API --> SVC
  CORE -.->|remontées signées| CON
```

**Solide** sur :

- intégrité des ventes et du stock ;
- audit et permissions ;
- évolution incrémentale (migrations, tests) ;
- déploiement **on-prem** au Bénin / FCFA.

**À ne pas sur-vendre** comme :

- plateforme nationale multi-tenant ;
- remplacement d'un ERP hospitalier ;
- architecture « hyperscale ».
