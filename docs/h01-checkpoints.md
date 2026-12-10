# H-01 — Checkpoint PostgreSQL des missions

## Implémentation

- Les missions utilisent `PostgresSaver` avec `thread_id=str(mission_id)`.
- Les invocations utilisent `durability="sync"` : les checkpoints sont écrits de façon synchrone.
- La connexion du checkpointer est dédiée à l'exécution et configurée avec `autocommit=True`, `dict_row` et `prepare_threshold=0`.
- Les tables LangGraph sont isolées dans le schéma PostgreSQL `harmonia_checkpoints`, séparé des tables métier `public.missions` et `public.tasks`.
- Le setup des migrations est protégé par un verrou consultatif PostgreSQL, puis exécuté de manière idempotente.
- Le sérialiseur active une allowlist stricte MsgPack (`allowed_msgpack_modules=None`) : aucun type Python arbitraire n'est reconstruit depuis la base.
- Le chemin de conversation simple n'utilise pas le checkpointer.

## Reprise après interruption

- Les missions en statut `running` peuvent être reprises uniquement si le verrou consultatif d'exécution est libre ; une mission encore active répond 409.
- Les tâches restées `running` sont remises en file après acquisition exclusive du verrou.
- Si le worker s'est arrêté avant le premier checkpoint, la reprise utilise les tâches métier déjà commitées : tâches présentes => reprendre l'exécution ; aucune tâche => relancer la planification. Cela évite de dupliquer un plan qui avait été commité juste avant le crash.
- Si un checkpoint existe, LangGraph reprend depuis la dernière super-étape validée.

## Validation

- Test de l'isolation du schéma et du setup répété.
- Test d'interruption d'un nœud, fermeture du premier saver, puis reprise du même thread depuis une nouvelle connexion.
- Les tests d'intégration existants couvrent les approbations, l'interruption coopérative, la reprise et la non-réexécution des tâches déjà terminées.

## Limites connues

Le nœud `execute` reste une super-étape métier contenant plusieurs tâches. Les statuts et résultats de chaque tâche restent donc enregistrés dans `public.tasks` ; le checkpoint LangGraph garantit la reprise entre super-étapes. La reprise fine au milieu d'une tâche dépend du statut `running` déjà persisté et du rejeu sûr de l'appel agent.
