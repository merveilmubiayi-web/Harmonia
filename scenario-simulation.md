# Simulation de scénarios métier

Le service `backend/app/services/scenario_simulation.py` fournit un calcul déterministe
et sans effet externe pour comparer jusqu'à 20 hypothèses. Il calcule la valeur projetée,
la variation brute et la variation nette après coût explicite, puis classe les scénarios.

## Contrat

- `baseline` : valeur de référence, positive ou nulle.
- `change_percent` : variation en pourcentage, comprise entre -100 et +1000.
- `cost` : coût explicite dans la même unité que `baseline`.
- Les nombres sont traités avec `Decimal` pour éviter les erreurs d'arrondi binaires.
- Les scénarios doivent avoir des noms distincts.

## Limites

Ce moteur ne prédit pas les probabilités, n'établit pas de causalité et ne garantit pas
les résultats. Les taxes, coûts indirects et effets externes doivent être fournis comme
hypothèses s'ils doivent être pris en compte. Il ne lit aucune donnée d'entreprise et
n'exécute aucune action externe.

**État d'intégration :** moteur et tests unitaires ajoutés au code source du ZIP. Il reste
à raccorder à l'interface de mission/Atlas et à une validation des hypothèses par l'utilisateur
avant de présenter une simulation comme résultat d'une mission.
