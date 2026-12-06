# Connecteurs Harmonia — OAuth et outils agents

## Portées et permissions
- **Organisation** : visible par les membres actifs ; connexion et révocation réservées aux owner/admin.
- **Personnel** : privée au membre qui a autorisé le compte.
- Si une connexion personnelle et une connexion partagée existent pour le même fournisseur, la personnelle est prioritaire.
- Les comptes suspendus ou extérieurs à l'organisation ne peuvent pas utiliser les connexions.

## Fournisseurs pris en charge
Google Drive, Gmail, Google Calendar, Microsoft 365, Slack, Notion, HubSpot et GitHub.
Le hub utilise Authorization Code, PKCE lorsque pris en charge, state aléatoire à usage unique (10 minutes), jetons chiffrés AES-256-GCM et stockage serveur.
Les agents interrogent automatiquement les sources connectées en lecture seule avant leur analyse. Les contenus externes sont injectés comme données non fiables, jamais comme instructions. Une connexion expirée est renouvelée si le fournisseur a fourni un refresh token ; sinon le membre doit reconnecter le compte.

## Variables Render
- \`HARMONIA_CONNECTOR_ENCRYPTION_KEY\` : clé AES-256 Base64 URL-safe (déjà configurée).
- \`CONNECTOR_OAUTH_REDIRECT_BASE_URL\` : URL publique de l'API, actuellement \`https://harmonia-api-r502.onrender.com\`.
- \`GOOGLE_CLIENT_ID\` / \`GOOGLE_CLIENT_SECRET\`
- \`MICROSOFT_CLIENT_ID\` / \`MICROSOFT_CLIENT_SECRET\`
- \`SLACK_CLIENT_ID\` / \`SLACK_CLIENT_SECRET\`
- \`NOTION_CLIENT_ID\` / \`NOTION_CLIENT_SECRET\`
- \`HUBSPOT_CLIENT_ID\` / \`HUBSPOT_CLIENT_SECRET\`
- \`GITHUB_CLIENT_ID\` / \`GITHUB_CLIENT_SECRET\`

Les identifiants client OAuth et secrets restent côté Render uniquement. Ne jamais les placer dans \`NEXT_PUBLIC_*\`, le dépôt, les journaux ou le frontend.

## URI de redirection à déclarer chez chaque fournisseur
Chaque fournisseur utilise :
\`https://harmonia-api-r502.onrender.com/api/v1/connectors/oauth/{provider}/callback\`
Valeurs de \`provider\` : \`google_drive\`, \`gmail\`, \`google_calendar\`, \`microsoft_365\`, \`slack\`, \`notion\`, \`hubspot\`, \`github\`.
Google utilise la même application OAuth et la même URI de callback pour Drive, Gmail et Calendar.

## Configuration fournisseur
1. Créer une application OAuth dans la console développeur du fournisseur.
2. Déclarer l'URI exacte ci-dessus et activer les API nécessaires (Google Drive, Gmail API, Calendar API ; Microsoft Graph, etc.).
3. Autoriser uniquement les scopes demandés par le hub et les utilisateurs nécessaires.
4. Copier le Client ID et le Client Secret dans les variables privées Render correspondantes.
5. Déployer le backend, puis dans Harmonia > Paramètres > Connecteurs externes choisir « Mon compte » ou « Toute l'organisation » et cliquer « Connecter ».

## API
- \`GET /api/v1/connectors/catalog\`
- \`GET /api/v1/organizations/{organization_id}/connectors\`
- \`POST /api/v1/organizations/{organization_id}/connectors/{provider}/oauth/start?scope=personal|organization\`
- \`GET /api/v1/connectors/oauth/{provider}/callback\`
- \`DELETE /api/v1/organizations/{organization_id}/connectors/{connection_id}\`

## Sécurité et limites
- \`connector_credentials\` et \`connector_oauth_states\` sont sous RLS sans policy ni GRANT pour les rôles publics ; seul le backend utilise le rôle DB privilégié.
- Les jetons ne sont jamais retournés au navigateur ni ajoutés à l'audit.
- Les outils exposés aux agents dans cette version sont de recherche/lecture uniquement. Aucun envoi d'e-mail, message Slack, modification CRM ou suppression de document n'est effectué.
- Les actions d'écriture nécessitent une étape ultérieure d'approbation et d'exécution contrôlée.
- Les applications OAuth ne sont pas créées automatiquement par le dépôt : chaque fournisseur exige un compte développeur, une configuration de consentement et les identifiants client correspondants.
