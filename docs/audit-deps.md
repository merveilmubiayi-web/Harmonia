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

## Cible H-00

| Distribution | Contrainte runtime | Version verrouillée |
|---|---|---:|
| langgraph | `==1.2.23` | 1.2.23 |
| langgraph-checkpoint | `==4.3.2` | 4.3.2 |
| langgraph-checkpoint-postgres | `>=3.1.3,<4.0.0` | 3.2.1 |
| langchain-core | `==1.8.4` | 1.8.4 |

La version 3.2.1 de `langgraph-checkpoint-postgres` reste dans la plage 3.x. Ses métadonnées déclarent `langgraph-checkpoint>=4.3.0,<5.0.0`, compatible avec la cible 4.3.2. La résolution complète doit encore être validée par CI.

## Changements

- Versions LangGraph et LangChain Core épinglées dans les deux fichiers de dépendances.
- Ajout de `langgraph-checkpoint-postgres` dans la plage demandée et verrouillage exact en 3.2.1.
- Ajout de `python-multipart==0.0.20` au fichier lock, déjà requis par le runtime.
- Retrait du code de diagnostic temporaire de `backend/app/main.py` après collecte des versions Render.
- Aucun changement de MissionState, du graphe métier ou des corps des nœuds plan/execute/finish.

## Conditions de clôture avant H-01

1. Résolution propre des dépendances dans CI.
2. Tests backend et compilation réussis.
3. Déploiement contrôlé sur Render et vérification des versions au runtime.
4. Confirmation que la combinaison de dépendances est cohérente.

Aucun checkpointer n'est activé par H-00. H-01 reste bloqué jusqu'à validation de ces contrôles.
