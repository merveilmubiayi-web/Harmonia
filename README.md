# AI TEAM — Starter kit (backend sécurisé)

AI TEAM est une plateforme SaaS multi-entreprises : chaque organisation travaille avec une équipe d'agents IA coordonnée par **ATLAS**. Les actions sensibles sont soumises à validation humaine côté serveur.

## Architecture

- **Frontend** : Next.js + TypeScript (`frontend/`). Connecté à Supabase Auth et à l'API (voir « Frontend » ci-dessous).
- **Backend** : FastAPI (`backend/`). Vérifie les JWT Supabase, applique les rôles, orchestre les missions.
- **Orchestration** : LangGraph (`backend/app/orchestrator/graph.py`). L'état d'une mission est stocké en base : une mission peut attendre une validation humaine puis reprendre.
- **Agents** (`backend/app/agents/`) : Recherche, Commercial, Analyste, Support, Auditeur (lancé en dernier par ATLAS, sur les résultats des autres).
- **Données** : Supabase PostgreSQL avec RLS (`supabase/migrations/`).

Flux d'une demande : authentification du jeton → résolution de l'organisation et du rôle côté serveur → plan d'ATLAS (LLM ou règles) corrigé par le serveur → exécution des agents autorisés → toute action sensible produit un brouillon et une **approbation en attente** → décision d'un approbateur (jamais du demandeur) → reprise de la mission → synthèse et journal d'audit.

## v0.4 — fiabilisation du cœur ATLAS

Avant cette version, une requête HTTP qui déclenchait ou reprenait une mission (`POST .../messages`, `POST .../approvals/{id}/decision`) gardait **une seule transaction PostgreSQL ouverte pendant toute sa durée**, y compris pendant les appels OpenAI (jusqu'à ~60s par tentative, 2 reprises incluses). Pour une décision d'approbation, cela voulait dire que le verrou `FOR UPDATE` posé sur la ligne de l'approbation restait posé pendant tout ce temps, bloquant toute autre tentative de décision sur la même ligne — et qu'une panne en cours de route pouvait annuler des résultats déjà obtenus.

Le correctif (`orchestrator/graph.py`, `services/approvals.py`, `services/conversations.py`) ajoute des points de validation explicites autour de chaque transition d'état importante, pour qu'aucun appel IA ne se produise avec une transaction ouverte :
- une tâche passe à `running` et c'est validé **avant** l'appel à l'agent ;
- le résultat (succès, échec, ou demande d'approbation) est validé juste après ;
- `decide_approval` valide la décision (et relâche donc le verrou) **avant** d'entrer dans `resume_mission` ;
- une tâche retrouvée `running` au début d'une reprise est simplement retentée — aucun connecteur externe n'existe encore, donc rejouer un agent ne duplique aucune action réelle.

Ce changement a une conséquence directe sur les tests : le mécanisme précédent (toute une requête de test dans une *savepoint*, jamais vraiment validée) est **incompatible** avec du code qui valide explicitement en cours de route (psycopg refuse un `commit()` à l'intérieur d'un bloc `with conn.transaction():` actif — vérifié empiriquement avant d'écrire le correctif). La fixture `db` (`tests/conftest.py`) a donc été revue : chaque requête de test passe maintenant par le **vrai** `get_conn()`, avec de vraies connexions indépendantes et de vrais commits, exactement comme en production ; l'isolement entre tests se fait par `TRUNCATE` avant chaque test plutôt que par un rollback global. C'est ce qui rend possibles les nouveaux tests de concurrence réelle (`tests/test_concurrency.py`), impossibles à écrire correctement avec l'ancien montage (une seule connexion partagée ne peut pas simuler deux requêtes concurrentes).

## v0.5 — connecteurs (cadre), missions, paramètres, invitations

- **Table `integrations`** (migration 4) : enregistre quels connecteurs existent pour une organisation et leur statut (`not_configured`, `connected`, `error`, `disconnected`), avec une **référence** de secret (nom, jamais la valeur). Gérée par `Capability.INTEGRATIONS_MANAGE` (propriétaire et administrateur uniquement). **Aucun connecteur n'exécute encore d'action réelle** : c'est le cadre, pas le branchement à un fournisseur précis — voir « Reste à faire ».
- **Renommer une organisation** : `PATCH /organizations/{id}`, propriétaire et administrateur.
- **Invitations par e-mail réelles** : si l'adresse n'a pas encore de compte, le serveur appelle l'API d'administration Supabase Auth (`app/supabase_admin.py`, clé `service_role`, jamais exposée au frontend) pour créer un compte non confirmé et envoyer l'e-mail d'invitation — **c'est Supabase lui-même qui envoie l'e-mail** (modèle « Invite user » du tableau de bord), aucun fournisseur tiers n'est nécessaire. La personne apparaît avec le statut `invited` jusqu'à sa première connexion authentifiée, qui la fait automatiquement passer à `active` (voir `app/access.py`).
- **Vue Missions/Tâches** (frontend) : liste des missions d'une organisation, détail d'une mission (tâches, statut, sortie de chaque agent, approbations liées).
- **Page Paramètres** (frontend) : renommage de l'organisation, gestion des connecteurs — visible seulement pour propriétaire/administrateur.

## v0.6 — refonte visuelle et pièces jointes sécurisées

Reconstruction de l'interface autour de la maquette fournie : fond violet très sombre, dégradé violet → magenta → or, tiroir de navigation plein écran, écran d'accueil avec orbe animé et actions rapides, fil de discussion avec carte de mission intégrée. `AppShell.tsx` remplace l'ancien `Workspace` dans la route principale ; `Workspace.tsx` reste conservé pour compatibilité.

- **Bouton micro / saisie vocale** : visible, **volontairement désactivé** (« bientôt disponible »). Ni capture audio ni transcription ne sont implémentées — ce n'est pas qu'un habillage restant à activer, c'est une fonctionnalité entière non construite (il faudrait a minima l'enregistrement audio côté navigateur et un point d'entrée de transcription côté serveur, par exemple Whisper).
- **Icône haut-parleur** (accueil) : décorative, désactivée, même logique que le micro.
- Composants ajoutés : `AppShell.tsx`, `Drawer.tsx`, `TopBar.tsx`, `HomeScreen.tsx`, `ConversationsList.tsx`, `OrbVisual.tsx`, `MessageInputBar.tsx` et les icônes SVG maison.
- `MissionsPanel.tsx` reconstruit en navigation liste ↔ détail, pensée mobile d'abord.
- **Pièces jointes** : bucket Supabase privé `harmonia-attachments`, références liées aux messages, accès contrôlé par RLS et extraction côté serveur pour PDF, DOCX, XLSX, PPTX, CSV, TXT, Markdown et JSON. Limites : 5 fichiers par message, 20 Mo par fichier.
- **Images** : téléversement et conservation sécurisés disponibles ; l'analyse visuelle par ATLAS n'est pas encore implémentée.
- Le backend utilise `SUPABASE_SERVICE_ROLE_KEY` uniquement côté serveur pour récupérer les documents privés après validation de l'organisation, de la conversation et de l'utilisateur. Ne jamais exposer cette clé dans le frontend.
- Le micro et le haut-parleur restent désactivés jusqu'à l'implémentation réelle de la transcription et de la synthèse vocale.

## Prérequis

- Python 3.11 ou plus récent (testé avec 3.12)
- Node.js 20 ou plus récent (frontend)
- Un projet Supabase de développement
- PostgreSQL 15 ou plus récent pour les tests locaux (testé avec PostgreSQL 16)

## Installation du backend

```bash
cd backend
python -m venv .venv
# Windows : .venv\Scripts\activate
# macOS/Linux : source .venv/bin/activate
pip install -r requirements-dev.txt
```

Pour reproduire exactement les versions testées : `pip install -r requirements.lock.txt`.

## Migrations Supabase

Appliquer **dans cet ordre**, une seule fois, dans le SQL Editor d'un projet de développement (ou via la CLI Supabase) :

1. `supabase/migrations/20261120053437_initial_schema.sql` — schéma initial et RLS de base.
2. `supabase/migrations/20261120053455_hardening_multi_tenant.sql` — durcissement : droits minimaux, clés composites garantissant qu'un enfant ne pointe pas vers une autre organisation, un seul propriétaire protégé, une seule approbation en attente par tâche, ordre fiable des événements.
3. `supabase/migrations/20261120053605_lock_security_definer_functions.sql` — révoque l'exécution de `is_active_org_member` et `has_org_role` pour `anon`. Supabase accorde `EXECUTE` à `anon` par défaut à la création d'une fonction (privilège par défaut propre au projet, indépendant de `PUBLIC`), ce que la migration 2 ne révoquait pas.
4. `supabase/migrations/20261122203157_integrations_table.sql` — table `integrations` (RLS activée, lecture seule pour `authenticated` : toute écriture passe par l'API, jamais directement).
5. `supabase/migrations/20261205000211_harmonia_attachments_storage.sql` — bucket privé, table des pièces jointes et politiques RLS.
6. `supabase/migrations/20261205000317_harmonia_attachment_fk_indexes.sql` — index sur les clés étrangères des pièces jointes.

Ces six migrations sont **déjà appliquées** sur le projet Supabase « Harmonia » (`yekdqdyhftvwhgqmkmep`, organisation merveilmubiayi-web) : les noms de fichiers correspondent exactement aux versions enregistrées côté Supabase, pour rester compatibles avec la CLI (`supabase db pull` / `db push`). Pour un nouveau projet de développement, appliquer les six dans l'ordre ci-dessus.

Vérifier ensuite que le rôle utilisé par `DATABASE_URL` contourne RLS (requête à exécuter avec ce rôle) :

```sql
select rolbypassrls from pg_roles where rolname = current_user;  -- doit renvoyer true
```

## Variables d'environnement

Copier `.env.example` vers `.env` à la racine du dépôt, puis renseigner les valeurs. Ne jamais committer `.env`.

| Variable | Rôle |
|---|---|
| `DATABASE_URL` | Connexion PostgreSQL Supabase, côté serveur uniquement |
| `SUPABASE_URL` | Sert à vérifier l'émetteur des JWT et à récupérer la clé publique (JWKS) |
| `SUPABASE_JWT_SECRET` | Facultatif, uniquement pour les projets encore en HS256 |
| `SUPABASE_SERVICE_ROLE_KEY` | Côté serveur uniquement : invitations e-mail et téléchargement des pièces jointes privées après contrôle d'accès. Jamais dans le frontend |
| `FRONTEND_URL` | URL publique du frontend ; sert de redirection après acceptation d'une invitation |
| `OPENAI_API_KEY` | Vide = mode sans modèle : les agents signalent honnêtement qu'aucun modèle n'est configuré |
| `OPENAI_MODEL` | Modèle utilisé, `gpt-4.1-mini` par défaut |
| `CORS_ORIGINS` | Origines du frontend autorisées |
| `TEST_DATABASE_URL` | Base **de test** pour les tests d'intégration (nom contenant « test ») |

## Lancer le backend

```bash
cd backend
uvicorn app.main:app --reload
```

- API : http://127.0.0.1:8000
- Documentation interactive : http://127.0.0.1:8000/docs
- Santé : http://127.0.0.1:8000/health

## Frontend

Le frontend (`frontend/`, Next.js + TypeScript) est un client pur : il parle directement à Supabase Auth dans le navigateur (connexion, inscription), puis appelle l'API FastAPI avec le jeton obtenu. Il ne contient aucune clé secrète.

```bash
cd frontend
npm install
cp .env.local.example .env.local   # déjà pré-rempli avec l'URL et la clé anon du projet Harmonia
npm run dev
```

- App : http://localhost:3000
- `frontend/.env.local` (jamais committé) contient :
  - `NEXT_PUBLIC_SUPABASE_URL` et `NEXT_PUBLIC_SUPABASE_ANON_KEY` — publiques, sans risque à exposer au navigateur.
  - `NEXT_PUBLIC_API_URL` — adresse du backend FastAPI (`http://127.0.0.1:8000` en local).

Parcours couvert par l'interface :
- Connexion / création de compte (Supabase Auth, par e-mail et mot de passe).
- Si le projet exige la confirmation par e-mail, l'inscription affiche le message correspondant au lieu de connecter directement.
- Liste et création d'organisations ; le créateur devient propriétaire.
- Conversations : liste, création, envoi de messages à ATLAS, affichage de la réponse et du nombre d'approbations en attente.
- Navigation par **tiroir plein écran** (icône menu sur l'accueil, flèche retour ailleurs) plutôt que des onglets côte à côte — pensé mobile d'abord. Depuis le tiroir : **Conversations**, **Validations** (décision valider/rejeter, résultat affiché), **Membres** (invitation par e-mail, statut « Invité(e) » jusqu'à la première connexion, rôle, suspension/réactivation), **Missions** (liste puis détail : tâches, statut, sortie de chaque agent, approbations liées), **Paramètres** (propriétaire/administrateur uniquement : renommage, connecteurs).
- Accueil avec orbe animé, salutation, actions rapides, et carte de mission intégrée directement dans le fil de discussion (tâches avec barres de progression, validation en ligne).

`POST .../approvals/{id}/decision` enregistre lui aussi la réponse d'ATLAS dans `messages` (même logique que `post_message`) : rouvrir la conversation après une décision affiche bien la suite de l'échange, pas seulement l'onglet Validations.

Vérifié pour cette livraison : `npm run build` et `npx tsc --noEmit` passent sans erreur. Le round-trip réel navigateur → Supabase Auth → backend n'a pas pu être exécuté depuis cet environnement (pas d'accès réseau sortant vers `*.supabase.co` en dehors du connecteur Supabase) ; à tester en local avec les deux serveurs lancés.

## Tests

Les tests unitaires (JWT, permissions, planification) ne demandent aucune base. Les tests RLS et API demandent une base PostgreSQL vide dédiée aux tests : elle est entièrement réinitialisée à chaque session.

```bash
# PostgreSQL local (exemple Ubuntu) : sudo apt install postgresql, puis créer une base de test
createdb ai_team_test
export TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ai_team_test
cd backend && python -m pytest -v
```

Sans `TEST_DATABASE_URL`, les tests d'intégration sont **ignorés** (et non réussis) : `pytest -rs` les liste.

Ce que les tests vérifient :
- JWT : signature, expiration, audience, émetteur, rôle, algorithme, confusion HS256/ES256 (forgerie avec la clé publique).
- Rôles : matrice des permissions, un administrateur ne peut ni créer ni modifier un propriétaire.
- Planification : l'auditeur est toujours ajouté, une action sensible ne peut pas être masquée par le modèle, les agents inconnus sont rejetés.
- RLS PostgreSQL : anon sans accès, isolement entre organisations, écritures directes refusées, journal d'audit réservé aux administrateurs, clés composites, dernier propriétaire protégé, une seule approbation en attente par tâche.
- API de bout en bout : 401 / 403 / 404, cycle complet mission → approbation → reprise, auto-approbation refusée, double décision refusée (séquentielle), rejet, isolement entre organisations, journal d'audit sans contenu de message, persistance du message d'ATLAS après une décision, échec d'un agent sans interrompre les autres tâches, tâche non rejouée après une reprise (vérifié par comptage d'appels LLM).
- Concurrence réelle (`tests/test_concurrency.py`, avec de vrais threads et, pour l'un d'eux, une connexion PostgreSQL indépendante) : le verrou de l'approbation est relâché avant l'appel IA (preuve par `FOR UPDATE NOWAIT` pendant un appel ralenti délibérément), deux décisions concurrentes sur la même approbation donnent exactement un gagnant, une tâche retrouvée `running` après une interruption est retentée sans être dupliquée.
- Connecteurs et invitations (`tests/test_integrations_and_invitations.py`) : isolation RLS des connecteurs entre organisations, droits réservés à propriétaire/administrateur, référence de secret jamais confondue avec sa valeur, invitation d'une adresse sans compte (appel Supabase Admin simulé — jamais un vrai appel réseau dans les tests), promotion automatique `invited` → `active` à la première connexion, course gérée si le compte est créé entre-temps.

Suite complète : **87 tests**, tous réels (aucun n'est ignoré une fois `TEST_DATABASE_URL` défini).

## Endpoints principaux (`/api/v1`)

| Méthode | Chemin | Permission |
|---|---|---|
| GET | `/me` | authentifié |
| GET / POST | `/organizations` | authentifié (création : le créateur devient propriétaire) |
| PATCH | `/organizations/{id}` | propriétaire et administrateur |
| GET / POST | `/organizations/{id}/members` | membres / gestion des membres |
| PATCH | `/organizations/{id}/members/{user_id}` | gestion des membres (règles sur les propriétaires) |
| GET / POST | `/organizations/{id}/conversations` | lecture / création |
| GET / POST | `/organizations/{id}/conversations/{cid}/messages` | lecture / envoi à ATLAS |
| GET | `/organizations/{id}/missions[/{mid}]` | lecture |
| GET | `/organizations/{id}/approvals?status=pending` | lecture |
| POST | `/organizations/{id}/approvals/{aid}/decision` | approbateur, jamais le demandeur |
| GET | `/organizations/{id}/audit-logs` | propriétaire et administrateur |
| GET / POST | `/organizations/{id}/integrations` | lecture / gestion des connecteurs (propriétaire, administrateur) |
| PATCH / DELETE | `/organizations/{id}/integrations/{iid}` | gestion des connecteurs (propriétaire, administrateur) |

L'organisation n'est jamais lue depuis le corps de requête : elle vient du chemin, et son appartenance est vérifiée à chaque appel.

## Sécurité : ce qui est en place et ce qui ne l'est pas

En place :
- Vérification serveur des JWT Supabase sur chaque route protégée (HS256 et ES256/RS256 via JWKS).
- Isolement par organisation côté API (404 pour un non-membre) et côté base (RLS et clés composites).
- Aucune écriture métier directe depuis le navigateur : tout passe par le backend.
- Approbation humaine imposée par le serveur, sans auto-approbation, décision unique par demande.
- Action approuvée **non exécutée** tant qu'aucun connecteur n'existe : l'API ne prétend jamais qu'une action externe a eu lieu.
- Journal d'audit sans contenu de messages, sans sortie d'agent, sans secret.
- Clés OpenAI et Supabase uniquement côté serveur.

Pas encore en place (à traiter avant la production) :
- Quotas, limites de débit et budgets de tokens.
- Exécution des tâches en arrière-plan (aujourd'hui, la mission tourne dans la requête HTTP).
- Connecteurs réels (recherche web, e-mail, CRM) : la table `integrations` enregistre qu'un connecteur existe et son statut, mais aucun agent ne s'en sert encore pour agir réellement.
- Sauvegardes, supervision, tests de charge.

## Reste à faire

1. **Brancher un premier connecteur réel** : la table `integrations` et sa gestion existent (v0.5), mais aucun agent ne lit encore cette table ni n'exécute d'action via un vrai fournisseur. Reste à choisir lequel en premier (recherche web ? envoi d'e-mail ?) — décision produit, pas seulement technique.
2. **Test de bout en bout réel** : lancer `npm run dev` + `uvicorn` avec le vrai projet Supabase et vérifier à la main inscription → création d'organisation → mission → approbation → invitation d'un membre.
3. **Vérifier le modèle d'e-mail d'invitation** dans le tableau de bord Supabase (Authentication → Email Templates → Invite user) : non revu dans ce travail, le contenu par défaut peut ne pas convenir tel quel.
4. **Mission bloquée sans tâche après une panne pendant la planification** : si le processus est interrompu entre la création de la mission (validée) et la fin de l'insertion des tâches (un seul commit groupé), la mission reste `running` sans aucune tâche, et rien aujourd'hui ne permet de la reprendre (`resume_mission` n'accepte que `waiting_approval`). Fenêtre étroite, mais réelle. Corriger ça entièrement demanderait un changement de modèle de données que je n'ai pas fait sans confirmation.
5. **Décision enregistrée mais reprise en échec inattendu** : si `resume_mission` échoue après que la décision a été validée, la décision humaine reste acquise (voulu), mais la mission peut nécessiter une reprise manuelle qu'aucun endpoint ne propose encore.
6. **Tâches de fond** pour les missions longues, avec file d'attente — réduirait aussi la fenêtre du point 4.
7. **Stockage Supabase** pour les fichiers d'entreprise.
8. **Vérification avec une vraie clé OpenAI** : le chemin HTTP du client a été validé contre un faux serveur compatible, pas contre l'API réelle.
9. **Auditor consultatif uniquement** : il reçoit les résultats précédents et peut signaler des incohérences dans sa synthèse, mais ne peut pas bloquer le statut final de la mission.
