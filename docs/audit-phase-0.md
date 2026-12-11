# Audit de phase 0 — Cartographie de l'existant

Date : 11 décembre 2026
Branche de travail : feat/pr-42-h1-h6-management
Base auditée : main, commit e9fec71cc3d81f0a6da421d1ad0923f3d971d9d8

## A. Déjà opérationnel dans le code

- Orchestration des missions par LangGraph : planification, exécution, décision Atlas et synthèse.
- Persistance métier des missions, tâches, approbations et activités dans PostgreSQL.
- Checkpoints LangGraph dans le schéma isolé harmonia_checkpoints, avec durabilité synchrone.
- Reprise manuelle des missions paused / waiting_approval / running, avec récupération des tâches running orphelines.
- Verrous consultatifs PostgreSQL par mission et protection contre les décisions d'approbation concurrentes.
- Tests de checkpoint, interruption, pause/reprise, concurrence et récupération de tâches orphelines.
- Politique de retry réseau bornée, timeouts, circuit breakers et classification des erreurs.
- Équipes : invitations, rôles, suspension, vérifications côté serveur.
- Agents : recruiter, research, business, analyst, support, writer, coder, code_auditor, legal_advisor, security_auditor et auditor.
- Connecteurs OAuth : Google Drive, Gmail, Google Calendar, Microsoft 365, Slack, Notion, HubSpot et GitHub.
- Mémoire personnelle et d'organisation, avec filtrage de contenu sensible.
- Isolation multi-tenant : RLS, permissions serveur et contraintes SQL inter-organisations.

## B. Présent, mais à améliorer

- La reprise après interruption existe, mais elle dépend encore d'un déclenchement explicite ; elle n'est pas entièrement autonome.
- Les checkpoints couvrent les frontières des super-étapes LangGraph ; la reprise au milieu d'une tâche dépend aussi de son statut métier et du rejeu de l'agent.
- Les décisions d'approbation sont consommées une seule fois, mais le traitement des résultats externes incertains doit être renforcé avant toute action d'écriture.
- L'interface Missions expose les missions, tâches et validations, mais n'offre pas encore un pilotage opérationnel complet.
- L'espace Membres gère les rôles et invitations, mais ne présente pas encore une vue consolidée des responsabilités et de la charge de travail.
- Les agents disposent de résultats structurés ; la supervision et l'observabilité doivent encore être rapprochées du cycle de vie durable des jobs.

## C. À construire ou compléter

- Worker applicatif raccordé à la file durable : la migration mission_jobs existe avec leases et verrous, mais aucun consommateur de cette file n'a été identifié dans le backend applicatif audité.
- Tableau de bord de direction avec indicateurs calculés à partir des données réelles.
- Gestion opérationnelle des tâches : affectations humaines, échéances, priorités, blocages et historique.
- Rapports de management quotidiens, hebdomadaires et mensuels.
- Actions d'écriture des connecteurs avec permissions, approbation et idempotence ; la documentation actuelle décrit des outils principalement en lecture seule.
- Abonnements, quotas, facturation et onboarding commercial.

## Conclusion

Harmonia dispose déjà d'un moteur IA spécialisé, d'un système de missions persistant, de contrôles d'accès multi-entreprises et de connecteurs. La priorité est de fiabiliser et rendre autonome l'exécution des missions sans remplacer les agents, les conversations, la mémoire ni les connecteurs existants.

## Limites de l'audit

Cette cartographie est fondée sur l'inspection du dépôt GitHub et des tests présents. Elle ne prouve pas à elle seule l'état réel de toutes les variables Render, des migrations déjà appliquées en production, ni l'activation de chaque fournisseur OAuth. Ces éléments nécessitent une vérification de l'environnement déployé.


## H-01.1 — Reprise après interruption de la planification

Statut : implémenté sur la branche de travail, non fusionné.

- Si la planification échoue avant la première persistance des tâches, la mission reste en pause et réutilisable ; le message original est conservé.
- La commande « continue » reprend la même mission au lieu d'en créer une nouvelle.
- La décision de reprise se fonde sur la présence réelle des tâches métier : un checkpoint technique isolé ne suffit plus à sauter le nœud de planification.
- Si le plan métier existe déjà mais que le checkpoint manque, l'exécution reprend à partir des tâches persistées.
- Un test d'intégration simule l'interruption du planificateur, puis vérifie la reprise, la conservation de l'objectif et l'absence de mission/tâches dupliquées.

Validation GitHub Actions : run 48772489490 — build frontend réussi, compilation backend réussie, tests backend réussis (301 passed, 6 warnings).

Cette validation porte sur la branche isolée. Aucune fusion ni mise en production n'a été effectuée.

## H-01.2 — Reprise après décision d'approbation

Statut : couverture de reprise ajoutée et validée par test d'intégration.

- Le test simule un arrêt du processus après l'enregistrement durable de la décision « approuvée », mais avant l'appel de reprise du graphe.
- La reprise explicite retrouve la décision existante, termine la tâche correspondante, poursuit les étapes restantes et conserve le même identifiant de mission.
- Aucun nouvel envoi externe n'est simulé ni déclenché par ce test : l'idempotence des effets externes reste traitée séparément dans H-01.4.

Validation GitHub Actions : run 48772952255 — build frontend réussi, compilation backend réussie, tests backend réussis (302 passed, 6 warnings).

Aucune fusion ni mise en production n'a été effectuée.
