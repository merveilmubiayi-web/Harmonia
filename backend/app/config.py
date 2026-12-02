"""Configuration du backend.

Toutes les clés (OpenAI, Supabase, base de données) restent côté serveur.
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

    # Supabase Auth : l'URL sert à retrouver la clé publique JWKS et l'émetteur attendu.
    supabase_url: str | None = None
    # Secret JWT des projets Supabase encore en HS256 (legacy). Facultatif.
    supabase_jwt_secret: str | None = None
    # Clé service_role : UNIQUEMENT pour inviter un utilisateur par e-mail (app/supabase_admin.py).
    # Jamais utilisée ailleurs, jamais exposée au frontend. Sans elle, l'invitation d'une
    # adresse sans compte existant échoue proprement (503) plutôt que de faire semblant.
    supabase_service_role_key: str | None = None

    # URL publique du frontend, utilisée comme redirection après acceptation d'une invitation.
    frontend_url: str = "http://localhost:3000"

    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"

    # Origines autorisées pour le navigateur, séparées par des virgules.
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
