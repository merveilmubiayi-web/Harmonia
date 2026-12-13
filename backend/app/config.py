"""Configuration du backend.

Toutes les clés (OpenAI, OpenRouter, Supabase, base de données) restent côté serveur.
Le fichier .env est lu à la racine du dépôt puis dans backend/ ; les variables
d'environnement réelles ont priorité.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ROOT_DIR / "backend" / ".env"),
        extra="ignore",
    )

    # Chaîne de connexion PostgreSQL Supabase (rôle serveur, jamais côté navigateur).
    database_url: str | None = None

    # Active le routage asynchrone vers le worker PostgreSQL dédié (désactivé par défaut).
    mission_queue_enabled: bool = False

    # Supabase Auth : l'URL sert à retrouver la clé publique JWKS et l'émetteur attendu.
    supabase_url: str | None = None
    # Secret JWT des projets Supabase encore en HS256 (legacy). Facultatif.
    supabase_jwt_secret: str | None = None
    # Clé service_role : uniquement pour les invitations e-mail et le téléchargement
    # serveur des pièces jointes privées. Jamais exposée au frontend.
    supabase_service_role_key: str | None = None

    # URL publique du frontend, utilisée comme redirection après acceptation d'une invitation.
    frontend_url: str = "http://localhost:3000"

    # Fournisseur LLM : "openai" (défaut) ou "openrouter".
    llm_provider: str = "openai"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openrouter_api_key: str | None = None
    openrouter_model: str = "openrouter/free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Recherche web : Tavily est prioritaire ; Exa reste disponible en compatibilité.
    # Les clés restent exclusivement côté backend.
    tavily_api_key: str | None = None
    exa_api_key: str | None = None

    # Claude Codeur API key is only used by the server-side proxy; never sent to runners.
    anthropic_api_key: str | None = None

    # Dedicated research model; never changes ATLAS's default LLM.
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"

    # CinetPay : clés serveur uniquement (sandbox d'abord, sk_live_ seulement après validation).
    cinetpay_enabled: bool = False  # Activation explicite après validation des identifiants et du webhook.
    cinetpay_api_key: str | None = None
    cinetpay_api_password: str | None = None
    cinetpay_webhook_base_url: str = "https://harmonia-api-r502.onrender.com"

    # Shared secret used only by the scheduled Render recruitment scan.
    recruitment_watch_token: str | None = None

    # Web Push VAPID credentials (private key is server-only).
    web_push_vapid_public_key: str | None = None
    web_push_vapid_private_key: str | None = None
    web_push_vapid_subject: str | None = None

    # Cle AES-256 de chiffrement des jetons OAuth des connecteurs (base64 URL-safe).
    # A definir dans Render ; ne jamais prefixer NEXT_PUBLIC_.
    connector_encryption_key: str | None = None
    connector_oauth_redirect_base_url: str = "https://harmonia-api-r502.onrender.com"

    # MCP server catalog: deployment-managed JSON; never editable by organization members.
    mcp_servers_json: str | None = None

    google_client_id: str | None = None
    google_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    slack_client_id: str | None = None
    slack_client_secret: str | None = None
    notion_client_id: str | None = None
    notion_client_secret: str | None = None
    hubspot_client_id: str | None = None
    hubspot_client_secret: str | None = None
    github_client_id: str | None = None
    github_client_secret: str | None = None
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None

    # Origines autorisées pour le navigateur, séparées par des virgules.
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
