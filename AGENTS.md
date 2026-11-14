# Instructions pour les agents

Pharmacie 360 se pilote en **français**, pour un développeur novice. Le détail
des règles de session est dans `agent.md` (à lire en premier).

## Chantier Super admin

Si la tâche concerne une officine distante, une licence, la console, une
remontée, une mise à jour, une maintenance ou une issue du chantier
multi-officines :

1. Lire `docs/super-admin/PASSATION.md` **en entier** avant de modifier le code.
2. Le plan est `docs/super-admin/PLAN-SUPER-ADMIN.md`. Les tickets sont
   `docs/super-admin/TICKETS.md`.
3. Prendre la première issue ouverte et non bloquée de l'épique, dans l'ordre
   SA-01, SA-02, …
4. Une branche et une PR par issue. Tests d'abord. `pytest` vert. Ne pas merger.
   Ne pas réécrire l'historique sans accord de Sambo.

La caisse hors ligne, le journal d'audit inaltérable et les quatre rôles
existants ne se cassent pas. `PHARMACIE_CONSOLE_URL` vide ne bloque aucune vente.
