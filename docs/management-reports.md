# H-05 — Rapports et indicateurs de management

## Objectif

Produire des rapports hebdomadaires et mensuels qui synthétisent l'activité, les résultats, la charge de l'équipe et les points à améliorer.

## Périodes

- Hebdomadaire : les 7 derniers jours.
- Mensuel : les 30 derniers jours.
- Chaque rapport indique ses dates de début/fin et son horodatage de génération.

## Indicateurs

- Missions créées, terminées et en échec sur la période.
- Tâches créées, terminées et en échec sur la période.
- Tâches ouvertes, en retard, bloquées et validations actuellement en attente.
- Taux de résolution calculé uniquement sur les tâches terminées et en échec ; il est non calculable si aucune tâche n'est résolue.
- Résultats par agent et synthèse par membre de l'équipe.
- Missions récentes et progression des tâches.

## Recommandations

Les recommandations sont générées à partir de règles déterministes sur les retards, blocages, validations et échecs observés. Chaque recommandation indique les éléments qui la justifient. Aucune donnée financière ou productivité non enregistrée n'est inventée.

## Sécurité

- Lecture limitée à l'organisation active et à la capacité `mission:read`.
- Les membres sans `audit:read` voient une activité réduite aux mises à jour des tâches.
- Aucun payload d'audit, secret, prompt ou contenu de conversation n'est exporté.
- Les noms de membres qui ne disposent pas d'un nom d'affichage sont anonymisés dans les rapports.

## Export

L'interface propose un export CSV compatible avec les tableurs francophones (séparateur point-virgule, BOM UTF-8). Les cellules sont échappées et neutralisées contre les formules CSV.

## Validation

Tests des agrégats, du taux de résolution, des recommandations, des synthèses par agent/membre, des périodes, de l'isolation multi-tenant et des activités visibles selon le rôle.
