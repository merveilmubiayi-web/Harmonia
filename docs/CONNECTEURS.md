# Hub de connecteurs Harmonia

## Modèle d'accès

- **Organisation** : une connexion est partagée entre les membres actifs de l'organisation. Seuls owner/admin peuvent la révoquer ou l'administrer.
- **Personnel** : la connexion appartient à un membre. Elle n'est visible et utilisable que par ce membre.
- **Priorité** : lorsqu'un membre dispose d'une connexion personnelle et qu'une connexion partagée existe pour le même fournisseur, le hub choisit la connexion personnelle.
- Les membres suspendus et les utilisateurs hors organisation ne peuvent pas accéder aux connexions.

## Sécurité

- Les jetons OAuth ne sont jamais retournés au frontend ni inclus dans les logs.
- `connector_credentials` et `connector_oauth_states` n'ont aucune policy RLS pour les rôles publics et aucun GRANT à `anon` ou `authenticated`.
- Les jetons sont chiffrés avec AES-256-GCM côté backend. La clé `HARMONIA_CONNECTOR_ENCRYPTION_KEY` doit être une clé aléatoire de 32 octets encodée en Base64 URL-safe.
- Les scopes accordés sont enregistrés pour limiter chaque action à l'autorisation réellement donnée.
- Les actions externes qui écrivent (envoyer un e-mail, publier un message, modifier un CRM, supprimer un document) doivent passer par le système d'approbation existant. Lecture et brouillon peuvent être sans approbation.
- La révocation supprime immédiatement les jetons stockés et conserve une trace d'audit.

## Activation

1. Appliquer la migration `20261206233000_shared_personal_connectors.sql`.
2. Générer une clé avec :
   `python -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`
3. Ajouter cette valeur dans Render sous `HARMONIA_CONNECTOR_ENCRYPTION_KEY`.
4. Créer une application OAuth chez le fournisseur, configurer les URI de redirection et enregistrer les identifiants client côté Render uniquement.
5. Implémenter/activer le flux OAuth Authorization Code + PKCE du fournisseur, vérifier strictement `state`, échanger le code côté serveur, puis appeler `store_oauth_tokens`. Les états OAuth sont à usage unique et expirent rapidement.
6. Les outils agents doivent appeler `get_access_token` via le hub, jamais interroger `connector_credentials` directement.

## Catalogue initial

Google Drive, Gmail, Google Calendar, Microsoft 365, Slack, Notion, HubSpot et GitHub.

Le dépôt contient maintenant le registre, le modèle partagé/personnel, les contrôles d'accès, le coffre chiffré et les routes de consultation/révocation. Les connexions OAuth réelles ne sont pas encore activables tant que les applications OAuth fournisseur et leurs callbacks ne sont pas configurés. Le catalogue n'affiche donc pas de faux état « connecté ».
