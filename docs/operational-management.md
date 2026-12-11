# H-03 — Management opérationnel

## Objectif

Rendre explicites les responsabilités humaines autour des missions et tâches produites par ATLAS, sans confondre l'affectation d'un collaborateur avec l'état d'exécution d'un agent.

## Modèle

La migration `20261211190000_operational_management.sql` :

- ajoute `missions.responsible_user_id`, initialisé avec le créateur pour les missions existantes ;
- ajoute `tasks.assigned_to` pour le collaborateur chargé du suivi ;
- ajoute `tasks.blocked_reason` et `tasks.blocked_at` pour signaler un blocage humain sans falsifier le statut d'exécution de l'agent ;
- un blocage actif met la mission en pause ; après levée du blocage, la reprise reste une action explicite et n'est jamais automatique.
- ajoute des index pour les recherches par responsable, affectation et blocage.

Les priorités et échéances (`tasks.priority`, `tasks.due_at`) sont introduites par la migration H-02.

## API et permissions

- `GET /organizations/{id}/operations` : équipe, charge, missions responsables et tâches actives.
- `PATCH /organizations/{id}/missions/{mission_id}/management` : changer le responsable d'une mission.
- `PATCH /organizations/{id}/tasks/{task_id}/management` : affecter/désaffecter une tâche, régler priorité et échéance, signaler ou lever un blocage.
- Tous les changements vérifient que l'affecté est un membre actif de la même organisation.
- La lecture exige `mission:read`; les modifications exigent `operations:manage`, réservé aux propriétaires et administrateurs.
- Chaque modification est tracée dans le journal d'audit sans enregistrer le texte du motif de blocage.
- Le graphe refuse de poursuivre une tâche encore bloquée ; une tentative de reprise avant levée du blocage remet la mission en pause.

## Interface

L'onglet Opérations présente :

- la charge par membre : tâches actives, retards, blocages et missions pilotées ;
- les responsables de missions ;
- les affectations, priorités, échéances et blocages des tâches ;
- une consultation seule pour les rôles qui ne peuvent pas gérer les opérations.

## Validation

Tests de permissions, d'affectation à un membre actif, de refus d'un utilisateur extérieur, de modification/effacement des échéances et blocages, de calcul de charge et d'isolation multi-tenant.
