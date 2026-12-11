# H-04 — ATLAS connecté aux données de management

## Objectif

ATLAS doit pouvoir répondre aux questions de pilotage d'une PME à partir des données réelles de l'organisation : activité, missions en retard, validations, blocages, charge de l'équipe, progression et tendances de tâches.

## Détection et routage

Les demandes de bilan, d'indicateurs, de retards, de validations, d'échéances, de charge d'équipe, de blocages et d'avancement sont routées de façon déterministe vers l'Analyste. Les recherches d'emploi conservent leur routage prioritaire vers Recruteur. Les demandes ordinaires de création de mission ne sont pas classées comme questions de management.

## Source interne

`management_insights.get_management_context` construit un instantané à partir des services du tableau de bord et des opérations :

- indicateurs de missions et de tâches ;
- tâches créées, terminées et en échec sur 30 jours ;
- missions récentes et missions demandant une attention ;
- échéances dépassées ou proches et priorités ;
- charge des membres, retards et blocages ;
- activité récente autorisée par le rôle.

L'instantané est filtré par l'organisation active et n'inclut ni contenu des conversations, ni prompts, ni secrets, ni adresses e-mail des membres. Les événements d'audit sont réduits à leur type et à leur date.

## Fiabilité des réponses

- ATLAS reçoit la date de génération et le périmètre des données.
- Les chiffres doivent correspondre aux valeurs fournies.
- Une donnée absente (par exemple chiffre d'affaires ou échéance non renseignée) doit être signalée comme absente, jamais inventée.
- Les faits mesurés sont séparés des recommandations.
- Une recommandation ne signifie pas qu'une action a été exécutée.
- Le contexte est recalculé lors d'une reprise ; pour les missions en file, il est construit par le worker au moment de l'exécution.

## Limites

H-04 est en lecture seule. Les affectations, priorités, échéances, blocages et reprises restent des opérations humaines via l'interface H-03. Les connecteurs externes ne sont pas présentés comme sources actives tant que leur disponibilité et leurs permissions n'ont pas été vérifiées.

## Validation

Tests de détection d'intention, de routage déterministe vers Analyste, de transmission des métriques réelles, de filtrage multi-tenant et d'absence de fuite d'adresses e-mail ou de contenu de conversation.
