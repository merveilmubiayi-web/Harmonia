"""Vérification côté serveur des JWT émis par Supabase Auth.

- Projets à clés asymétriques (RS256 / ES256) : clé publique récupérée via JWKS.
- Projets legacy (HS256) : secret SUPABASE_JWT_SECRET, jamais exposé au client.

Contrôles : algorithme autorisé, signature, expiration, audience "authenticated",
émetteur, rôle Postgres "authenticated", identifiant utilisateur (sub) valide.
L'organisation n'est jamais lue depuis le jeton : elle est toujours résolue par le serveur.
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.config import Settings, get_settings

ASYMMETRIC_ALGORITHMS = frozenset({"RS256", "ES256"})
EXPECTED_AUDIENCE = "authenticated"
REQUIRED_CLAIMS = ["exp", "sub", "aud", "iss"]


class InvalidTokenError(Exception):
    """Jeton refusé. Le détail reste interne et n'est jamais renvoyé au client."""


@dataclass(frozen=True)
class AuthUser:
    id: UUID
    email: str | None


class SupabaseTokenVerifier:
    def __init__(
        self,
        supabase_url: str,
        jwt_secret: str | None = None,
        jwks_client: Any | None = None,
    ) -> None:
        base = supabase_url.rstrip("/")
        self.issuer = f"{base}/auth/v1"
        self._jwt_secret = jwt_secret or None
        self._jwks = jwks_client or PyJWKClient(f"{self.issuer}/.well-known/jwks.json", cache_keys=True)

    def verify(self, token: str) -> AuthUser:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("en-tête JWT illisible") from exc

        algorithm = header.get("alg")
        if algorithm == "HS256":
            if not self._jwt_secret:
                raise InvalidTokenError("HS256 non configuré côté serveur")
            key: Any = self._jwt_secret
        elif algorithm in ASYMMETRIC_ALGORITHMS:
            try:
                key = self._jwks.get_signing_key_from_jwt(token).key
            except Exception as exc:
                raise InvalidTokenError("clé de signature introuvable") from exc
        else:
            raise InvalidTokenError("algorithme non autorisé")

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience=EXPECTED_AUDIENCE,
                issuer=self.issuer,
                options={"require": REQUIRED_CLAIMS},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(str(exc)) from exc

        if claims.get("role") != "authenticated":
            raise InvalidTokenError("rôle non autorisé")
        # Supabase anonymous users receive role="authenticated" too; they must
        # never be treated as signed-in Harmonia members.
        if claims.get("is_anonymous") is True:
            raise InvalidTokenError("session anonyme non autorisée")
        try:
            user_id = UUID(str(claims["sub"]))
        except ValueError as exc:
            raise InvalidTokenError("identifiant utilisateur invalide") from exc
        email = claims.get("email")
        return AuthUser(id=user_id, email=email if isinstance(email, str) else None)


_bearer = HTTPBearer(auto_error=False)


@lru_cache
def _cached_verifier(supabase_url: str, jwt_secret: str | None) -> SupabaseTokenVerifier:
    return SupabaseTokenVerifier(supabase_url, jwt_secret)


def get_token_verifier(settings: Settings = Depends(get_settings)) -> SupabaseTokenVerifier:
    if not settings.supabase_url:
        raise HTTPException(status_code=503, detail="Authentification non configurée")
    return _cached_verifier(settings.supabase_url, settings.supabase_jwt_secret)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: SupabaseTokenVerifier = Depends(get_token_verifier),
) -> AuthUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return verifier.verify(credentials.credentials)
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton invalide ou expiré",
            headers={"WWW-Authenticate": "Bearer"},
        )
