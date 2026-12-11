"""Vérification des JWT Supabase : aucun jeton douteux ne doit passer."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.auth import InvalidTokenError, SupabaseTokenVerifier
from tests.support import TEST_JWT_SECRET, TEST_SUPABASE_URL, make_token


@pytest.fixture
def verifier() -> SupabaseTokenVerifier:
    return SupabaseTokenVerifier(TEST_SUPABASE_URL, TEST_JWT_SECRET)


def test_valid_hs256_token_yields_user(verifier):
    user_id = uuid.uuid4()
    user = verifier.verify(make_token(user_id, "alice@example.test"))
    assert user.id == user_id
    assert user.email == "alice@example.test"


@pytest.mark.parametrize(
    "overrides",
    [
        {"expires_in": -60},
        {"audience": "anon"},
        {"issuer": "https://autre-projet.supabase.co/auth/v1"},
        {"role": "anon"},
        {"secret": "mauvais-secret-" + "y" * 32},
    ],
    ids=["expire", "mauvaise-audience", "mauvais-emetteur", "mauvais-role", "mauvaise-signature"],
)
def test_invalid_hs256_tokens_are_rejected(verifier, overrides):
    with pytest.raises(InvalidTokenError):
        verifier.verify(make_token(uuid.uuid4(), **overrides))


def test_unsigned_token_is_rejected(verifier):
    token = jwt.encode({"sub": str(uuid.uuid4()), "role": "authenticated"}, None, algorithm="none")
    with pytest.raises(InvalidTokenError):
        verifier.verify(token)


def test_hs256_is_refused_when_no_secret_is_configured():
    verifier = SupabaseTokenVerifier(TEST_SUPABASE_URL, None)
    with pytest.raises(InvalidTokenError):
        verifier.verify(make_token(uuid.uuid4()))


def _forge_hs256_with(key_bytes: bytes, claims: dict) -> str:
    """Forge manuellement un jeton HS256 (PyJWT refuse de signer HMAC avec une clé PEM)."""
    def b64(data: bytes) -> bytes:
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    signing_input = header + b"." + body
    signature = b64(hmac.new(key_bytes, signing_input, hashlib.sha256).digest())
    return (signing_input + b"." + signature).decode()


def test_algorithm_confusion_is_rejected():
    """Attaque classique : forger un HS256 avec la clé publique PEM. Le serveur doit refuser."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_pem = private_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)

    class FakeJWKS:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private_key.public_key())

    now = int(time.time())
    forged = _forge_hs256_with(public_pem, {
        "sub": str(uuid.uuid4()),
        "role": "authenticated",
        "aud": "authenticated",
        "iss": f"{TEST_SUPABASE_URL}/auth/v1",
        "iat": now,
        "exp": now + 3600,
    })
    verifier = SupabaseTokenVerifier(TEST_SUPABASE_URL, None, jwks_client=FakeJWKS())
    with pytest.raises(InvalidTokenError):
        verifier.verify(forged)


def test_es256_token_verified_with_jwks_key():
    private_key = ec.generate_private_key(ec.SECP256R1())

    class FakeJWKS:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private_key.public_key())

    verifier = SupabaseTokenVerifier(TEST_SUPABASE_URL, None, jwks_client=FakeJWKS())
    user_id = uuid.uuid4()
    user = verifier.verify(make_token(user_id, "bob@example.test", secret=private_key, algorithm="ES256"))
    assert user.id == user_id

    other_key = ec.generate_private_key(ec.SECP256R1())
    with pytest.raises(InvalidTokenError):
        verifier.verify(make_token(user_id, secret=other_key, algorithm="ES256"))



def test_anonymous_supabase_session_is_rejected(verifier):
    """Un JWT Supabase anonyme porte aussi role=authenticated : il reste interdit."""
    user_id = uuid.uuid4()
    token = jwt.encode(
        {
            "sub": str(user_id),
            "email": "anonymous@example.test",
            "role": "authenticated",
            "is_anonymous": True,
            "aud": "authenticated",
            "iss": f"{TEST_SUPABASE_URL}/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError, match="anonyme"):
        verifier.verify(token)


def test_regular_authenticated_session_without_anonymous_claim_is_allowed(verifier):
    """Les comptes inscrits et connectés conservent l'accès normal."""
    user_id = uuid.uuid4()
    user = verifier.verify(make_token(user_id, "member@example.test"))
    assert user.id == user_id
