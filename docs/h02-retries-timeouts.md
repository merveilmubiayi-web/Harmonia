# H-02 — Timeouts et retries réseau

## Politique

- Maximum : 3 tentatives au total.
- Délai initial : 0,5 seconde ; multiplicateur exponentiel : 2.
- Full jitter : chaque attente est tirée dans l'intervalle [0, délai maximal].
- Les retries sont réservés aux erreurs de transport transitoires explicitement listées.
- Les erreurs HTTP (4xx/5xx), de validation JSON/Pydantic et métier ne déclenchent pas de retry dans notre wrapper.
- Aucun retry ne relance un nœud LangGraph complet : les appels sont protégés à la frontière réseau, pour éviter de rejouer des effets métier déjà committés.

## Délais

- Tavily et Exa : timeout total 20 secondes, connexion 5 secondes.
- OpenAI/OpenRouter via le client compatible OpenAI : timeout 20 secondes.
- Les retries internes du SDK OpenAI sont désactivés ; la politique commune contrôle les tentatives réseau.

## Validation

Les tests unitaires vérifient le nombre maximum de tentatives, le backoff avec jitter, la propagation de la dernière erreur réseau et l'absence de retry pour les erreurs applicatives.

## Limites

La politique ne rend pas idempotent un fournisseur distant. Elle s'applique aux opérations de recherche et de génération, qui sont des requêtes de lecture/génération sans mutation métier locale. Les opérations d'écriture externes devront utiliser une clé d'idempotence et une politique spécifique avant tout retry.
