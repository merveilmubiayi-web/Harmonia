# Worker durable ATLAS — procédure d'activation

## État actuel

L'API Render `harmonia-api` exécute actuellement les missions en mode synchrone :
`MISSION_QUEUE_ENABLED` n'est pas activé et sa valeur par défaut est `false`.
Le worker durable existe dans `backend/app/mission_worker.py`, mais aucun service Render ne l'exécute actuellement.

Ne pas activer `MISSION_QUEUE_ENABLED=true` tant que le worker n'est pas démarré et connecté à la même base PostgreSQL. Sinon, les nouvelles missions seront placées dans `mission_jobs` sans consommateur.

## Ressource préparée

Le fichier `render-worker.yaml` décrit uniquement un service Render de type Background Worker :
- région Frankfurt, comme l'API actuelle ;
- commande `cd backend && python -m app.mission_worker` ;
- variables serveur partagées depuis `harmonia-api` par références Render, sans recopier les secrets dans Git ;
- déploiement automatique désactivé.

Le plan `starter` est un plan facturable. La création et le démarrage du service nécessitent une approbation explicite du propriétaire du compte Render après examen du coût affiché par Render.

## Ordre d'activation obligatoire

1. Faire valider le Blueprint Render et examiner le plan proposé, sans l'approuver automatiquement.
2. Confirmer le coût du worker et obtenir l'accord explicite avant sa création.
3. Vérifier que le worker démarre, se connecte à PostgreSQL et journalise son démarrage sans exposer de secrets.
4. Vérifier que les migrations de la file `mission_jobs` sont présentes dans la base cible.
5. Activer `MISSION_QUEUE_ENABLED=true` sur `harmonia-api` avec déploiement manuel.
6. Envoyer une mission de test authentifiée, vérifier son passage `queued → running → completed`, les tâches, la réponse finale et l'écriture du message dans la conversation.
7. Tester l'interruption/reprise et l'expiration d'un bail avant d'autoriser le trafic général.

## Sécurité opérationnelle

- Ne jamais activer la file avant le consommateur.
- Ne jamais coller de clés API dans ce dépôt ou dans les journaux.
- Conserver l'auto-déploiement Render désactivé ; déployer explicitement les commits validés.
- Ne pas appliquer de migration Supabase dans le cadre de cette procédure sans audit séparé et approbation.
- L'agent recruteur et la recherche d'emploi ne font pas partie de ce lot.
