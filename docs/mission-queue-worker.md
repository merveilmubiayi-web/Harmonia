# Worker durable des missions

La file utilise PostgreSQL/Supabase et la table `public.mission_jobs`. Aucun broker Redis n'est requis.

## Activation

Le mode asynchrone reste désactivé par défaut pour ne pas modifier le comportement de production avant le déploiement du consommateur.

1. Appliquer les migrations Supabase dans l'ordre, notamment `20261208220000_durable_mission_queue.sql` puis `20261211150000_mission_queue_worker_safety.sql`.
2. Appliquer également `20261211170000_connector_action_idempotency.sql` avant d'activer les actions Gmail approuvées.
3. Créer un service Render de type **Background Worker** depuis le dépôt Harmonia, répertoire racine `backend`.
4. Utiliser `pip install -r requirements.txt` comme commande de build et `python -m app.mission_worker` comme commande de démarrage.
5. Fournir au worker les mêmes variables serveur nécessaires au backend : `DATABASE_URL`, `LLM_PROVIDER`, et la clé/modèle du fournisseur choisi.
6. Définir `MISSION_QUEUE_ENABLED=true` sur le service API uniquement après que le worker est opérationnel. Laisser cette variable absente ou à `false` conserve l'exécution synchrone actuelle.

## Garanties

- Réclamation atomique via `FOR UPDATE SKIP LOCKED`.
- Bail renouvelé périodiquement ; arrêt gracieux sur SIGTERM/SIGINT.
- Jeton `lease_generation` (fencing) empêchant un ancien worker d'acquitter le job après réclamation par un autre.
- Tentatives bornées, temporisation exponentielle et remise en pause de la mission après épuisement.
- Une ligne unique par mission ; une mission déjà en file ou en cours n'est pas dupliquée.
- Le worker reprend le graphe LangGraph existant et conserve les validations humaines et les checkpoints.

## Déploiement

Aucun service Render n'est créé par ce changement. Le service worker est une ressource d'infrastructure supplémentaire et peut entraîner un coût. Il faut donc le créer et activer le drapeau de file séparément, après validation du budget et autorisation explicite.


## Actions externes approuvées — anti-doublon

La migration `20261211170000_connector_action_idempotency.sql` ajoute un registre durable, unique par demande d'approbation.

- La décision humaine et la réservation de l'action sont enregistrées dans la même transaction.
- Le fournisseur n'est appelé qu'après validation de cette réservation.
- Un résultat confirmé est conservé et renvoyé sans nouvel appel fournisseur.
- Une réservation laissée `executing` après un arrêt, ou marquée `unknown` après une réponse incertaine, n'est jamais rejouée automatiquement.
- Une vérification humaine dans le compte fournisseur est requise avant toute action corrective. Ce choix évite un double envoi lorsque le fournisseur a pu accepter la première requête sans que Harmonia ait reçu sa confirmation.

Cette garantie est volontairement « au plus une tentative automatique par approbation ». Elle ne prétend pas fournir une livraison exactement une fois chez les fournisseurs qui ne proposent pas de clé d'idempotence.
