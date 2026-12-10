# H-00 — Audit et alignement des dépendances

Date : 2026-12-10

## Versions observées sur Render avant correction

Le diagnostic temporaire au démarrage de `harmonia-api` a retourné :

| Distribution | Version observée |
|---|---:|
| langgraph | 1.3.2 |
| langgraph-checkpoint | 4.3.2 |
| langgraph-checkpoint-postgres | non installé |
| langchain-core | 1.9.4 |

Render installait `backend/requirements.txt` ; `requirements.lock.txt` n'était pas utilisé par la commande de build.

## Versions vérifiées après déploiement H-00

Les logs du build Render `dep-dcdhl9s0916s739iqmfg` confirment la résolution et l'installation suivantes :

| Distribution | Contrainte runtime | Version installée sur Render |
|---|---|---:|
| langgraph | `==1.2.23` | 1.2.23 |
| langgraph-checkpoint | `==4.3.2` | 4.3.2 |
| langgraph-checkpoint-postgres | `>=3.1.3,<4.0.0` | 3.3.0 |
| langchain-core | `==1.8.4` | 1.8.4 |

Le fichier lock est aligné sur la version `langgraph-checkpoint-postgres==3.3.0` effectivement résolue par Render. Le build a abouti et l'application FastAPI a démarré avec succès.

## Changements

- Versions LangGraph et LangChain Core épinglées dans les deux fichiers de dépendances.
- Ajout de `langgraph-checkpoint-postgres` dans la plage runtime et verrouillage exact sur 3.3.0, version observée sur Render.
- Ajout de `python-multipart` au fichier lock, déjà requis par le runtime.
- Retrait du code de diagnostic temporaire de `backend/app/main.py` après collecte des versions Render.
- Aucun changement de MissionState, du graphe métier ou des corps des nœuds plan/execute/finish.

## Conditions de clôture avant H-01

1. Résolution propre des dépendances dans CI.
2. Tests backend et compilation réussis.
3. Déploiement contrôlé sur Render et vérification des versions installées dans les logs de build.
4. Confirmation que les versions critiques LangGraph sont cohérentes entre contraintes runtime, lock et production.

Aucun checkpointer n'est activé par H-00. H-01 peut commencer après validation CI de cet alignement.
