"""Un seul appel à l'API d'administration Supabase Auth : inviter par e-mail.

C'est le seul endroit de l'application qui utilise la clé service_role, et la seule
raison de l'utiliser : créer un compte Supabase non confirmé pour quelqu'un qui n'en a
pas encore, afin de pouvoir créer immédiatement son appartenance à l'organisation
(colonne memberships.user_id, qui référence auth.users et ne peut donc pas pointer vers
personne). Le reste de l'application ne s'en sert jamais — tout le reste passe par le
JWT de la personne ou par la connexion PostgreSQL du rôle serveur (voir db.py).

Supabase envoie lui-même l'e-mail d'invitation (modèle « Invite user », configurable
dans le tableau de bord du projet) : aucun fournisseur d'e-mail tiers n'est nécessaire
pour cette fonctionnalité.
"""

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.config import get_settings

_TIMEOUT = httpx.Timeout(10.0)


class UserAlreadyExists(Exception):
    """L'adresse a déjà un compte Supabase (créé entre notre vérification et cet appel)."""


def invite_user_by_email(email: str) -> UUID:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "Les invitations par e-mail ne sont pas configurées sur ce serveur "
                "(SUPABASE_SERVICE_ROLE_KEY manquante)."
            ),
        )
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/invite"
    redirect_to = f"{settings.frontend_url.rstrip('/')}/"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
    }
    try:
        response = httpx.post(
            url,
            params={"redirect_to": redirect_to},
            headers=headers,
            json={"email": email},
            timeout=_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Supabase Auth est temporairement indisponible.") from exc

    if response.status_code in (200, 201):
        payload = response.json()
        user_id = payload.get("id") or (payload.get("user") or {}).get("id")
        if not user_id:
            raise HTTPException(status_code=502, detail="Réponse Supabase inattendue pour l'invitation.")
        return UUID(user_id)

    if response.status_code in (400, 409, 422) and "already" in response.text.lower():
        raise UserAlreadyExists(email)

    raise HTTPException(
        status_code=502,
        detail="Impossible de créer l'invitation Supabase pour cette adresse.",
    )
