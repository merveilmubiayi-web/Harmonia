# H-02 — Tableau de bord de management

## Objectif

Donner aux PME une vue synthétique de l'activité de leur organisation : ce qui avance, ce qui est bloqué, ce qui est en retard et les décisions humaines attendues. Les conversations et les missions restent accessibles depuis l'espace de travail.

## Données exposées

- Indicateurs : missions actives, validations en attente, missions en pause/en échec, missions terminées sur 30 jours, tâches ouvertes, tâches en retard et échéances des 7 prochains jours.
- Missions récentes : statut et progression des tâches.
- Attention requise : missions en attente de validation, en pause ou en échec.
- Échéances : priorité et date limite des tâches non terminales.
- Activité récente : journal d'audit pour les rôles qui disposent de `audit:read`; flux réduit aux mises à jour de tâches pour les autres membres.

## Modèle des échéances

La migration `20261211180000_management_dashboard.sql` ajoute :

- `tasks.priority` : `low`, `normal`, `high` ou `urgent` (valeur par défaut `normal` pour les tâches existantes).
- `tasks.due_at` : date limite facultative ; `NULL` signifie qu'aucune échéance n'a été définie.

Cette migration ne modifie aucune donnée métier existante et n'est pas appliquée à la production par ce travail.

## Sécurité

- L'API exige `mission:read` et filtre toutes les agrégations par l'organisation vérifiée côté serveur.
- Les données d'audit ne sont retournées qu'aux rôles disposant de `audit:read`.
- Les membres sans accès à l'audit voient uniquement une activité opérationnelle issue des tâches, sans payload d'audit.
- Aucun contenu de message, prompt, sortie d'agent ou secret n'est ajouté au tableau de bord.

## Validation attendue

- Agrégats corrects pour les statuts, validations, échéances et priorités.
- Isolation multi-tenant.
- Différence de visibilité entre activité d'audit et activité opérationnelle selon le rôle.
- Build frontend, compilation backend et suite de tests complète.
