# Cahier des charges technique — AI TEAM
Version 0.1 — 19 novembre 2026

## 1. Vision
AI TEAM est une plateforme SaaS polyvalente destinée aux entreprises. Elle fournit une interface conversationnelle permettant de déléguer des missions à plusieurs agents IA spécialisés. ATLAS est l'orchestrateur central, inspiré du fonctionnement conversationnel et de la coordination de JARVIS.

Le produit doit être configurable selon le secteur et la taille de chaque entreprise. Il ne doit pas supposer qu'un agent peut agir librement : chaque capacité dépend des outils connectés, des droits de l'organisation et des validations humaines requises.

## 2. Objectifs du MVP
1. Créer un espace isolé pour chaque entreprise.
2. Authentifier les utilisateurs et gérer les rôles.
3. Permettre une conversation avec ATLAS.
4. Transformer une demande en plan de tâches.
5. Déléguer les tâches à des agents spécialisés.
6. Centraliser les résultats et produire une réponse synthétique.
7. Afficher l'état des tâches et l'historique.
8. Mettre en attente les actions sensibles pour approbation humaine.
9. Tracer les décisions et actions dans un journal d'audit.

## 3. Profils utilisateurs
- Propriétaire : configure l'organisation, les abonnements et les intégrations.
- Administrateur : gère les membres, rôles, agents et paramètres.
- Collaborateur : lance des missions et consulte les résultats autorisés.
- Validateur : approuve ou refuse les actions qui nécessitent une autorisation.

## 4. Agents du MVP
### ATLAS — Orchestrateur
- Comprend l'intention et le contexte.
- Vérifie les capacités disponibles.
- Produit un plan de travail explicite.
- Sélectionne les agents spécialisés.
- Suit les résultats, gère les échecs et synthétise.
- Ne contourne jamais les permissions ni les approbations.

### Agent chercheur
Recherche et organise des informations à partir de sources et connecteurs autorisés.

### Agent commercial
Prépare des stratégies, scripts de prospection, propositions et suivis. L'envoi réel reste soumis aux autorisations.

### Agent analyste
Analyse les données d'entreprise accessibles et prépare des rapports. Il doit signaler les données manquantes et ne pas inventer de chiffres.

### Agent support
Rédige des réponses à partir de la base de connaissances autorisée. Escalade les cas incertains ou sensibles.

### Agent auditeur
Vérifie la cohérence, les sources, les risques, les permissions et la conformité des résultats avant restitution.

## 5. Architecture logique
- Frontend Next.js : chat, historique, espace entreprise, tâches, approbations, paramètres.
- API FastAPI : authentification, autorisation, conversations, missions, quotas, approbations.
- LangGraph : graphe d'exécution d'ATLAS et des agents.
- OpenAI : raisonnement et génération.
- Supabase Auth : identité.
- PostgreSQL : organisations, membres, conversations, messages, missions, tâches, approbations, journaux.
- Supabase Storage : fichiers d'entreprise avec accès contrôlé.
- Connecteurs : ajoutés progressivement et isolés derrière des outils avec permissions.

## 6. Flux d'une mission
1. L'utilisateur envoie une demande.
2. L'API authentifie l'utilisateur et résout son organisation.
3. Le moteur charge uniquement le contexte autorisé de cette organisation.
4. ATLAS classe la demande et propose un plan.
5. Le serveur vérifie que chaque agent et outil est autorisé.
6. Les agents exécutent les tâches autorisées.
7. L'agent auditeur contrôle les résultats.
8. Si une action sensible est demandée, une approbation est créée et l'exécution est suspendue.
9. ATLAS rassemble les résultats et répond.
10. Les événements sont journalisés.

## 7. Modèle de données initial
- organizations(id, name, plan, created_at)
- profiles(id, display_name)
- memberships(id, organization_id, user_id, role, status)
- conversations(id, organization_id, created_by, title, created_at)
- messages(id, conversation_id, organization_id, role, content, created_at)
- missions(id, organization_id, conversation_id, status, created_by, created_at)
- tasks(id, mission_id, organization_id, agent_key, status, input, output, created_at)
- approvals(id, organization_id, task_id, requested_by, status, decided_by, decided_at)
- audit_logs(id, organization_id, actor_id, event_type, payload, created_at)
- integrations(id, organization_id, provider, status, secret_reference)

Toutes les tables métier doivent porter un `organization_id` ou être reliées à une table qui le porte. Les politiques RLS doivent empêcher l'accès inter-entreprises.

## 8. Sécurité et gouvernance
- Vérifier les JWT côté serveur sur chaque route protégée.
- Ne jamais faire confiance à un `organization_id` envoyé librement par le navigateur.
- Appliquer le contrôle d'accès côté API et dans PostgreSQL RLS.
- Ne jamais exposer la clé service role Supabase dans le frontend.
- Stocker les secrets dans un coffre ou un gestionnaire de secrets.
- Utiliser des listes d'outils autorisés et des permissions minimales.
- Exiger une approbation explicite pour les opérations externes ou irréversibles.
- Définir des quotas, limites de débit, budgets de tokens et délais d'exécution.
- Journaliser les actions sans stocker inutilement les secrets ou données sensibles.
- Séparer les données et la mémoire de chaque organisation.

## 9. Expérience utilisateur
- Chat principal avec ATLAS.
- Indicateur de mission et étapes en cours.
- Vue des agents mobilisés.
- Résultats par tâche et réponse finale consolidée.
- Centre d'approbations.
- Historique des conversations et missions.
- Paramètres de l'entreprise, membres, rôles et intégrations.

## 10. Hors périmètre du premier MVP
- Exécution libre d'actions sur Internet ou sur les comptes clients.
- Paiements et transferts automatiques.
- Agents qui modifient du code ou des données de production sans validation.
- Promesse d'autonomie générale ou de fonctionnement sans supervision.

## 11. Critères d'acceptation du MVP
- Un utilisateur ne peut accéder qu'aux données de son organisation.
- ATLAS peut transformer une demande en tâches et sélectionner des agents.
- Les agents retournent des résultats structurés.
- Les erreurs d'un agent sont visibles et gérées.
- Une action nécessitant approbation reste bloquée tant qu'elle n'est pas approuvée.
- Les événements importants sont traçables.
- Les tests couvrent les permissions et l'isolation multi-tenant.

## 12. Feuille de route
Phase 1 : socle technique, dépôt, configuration, API et interface.
Phase 2 : Supabase Auth, organisations, rôles et RLS.
Phase 3 : ATLAS et orchestration LangGraph.
Phase 4 : agents spécialisés et mémoire.
Phase 5 : approbations, audit et connecteurs.
Phase 6 : tests, observabilité, facturation et déploiement.
