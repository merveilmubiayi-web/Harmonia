"""Configuration des tests.

Les tests n'utilisent jamais la configuration réelle (.env) : l'environnement est fixé ici,
avant l'import de l'application. Les tests d'intégration exigent TEST_DATABASE_URL,
pointant vers une base de test dont le nom contient « test ».
"""

import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg
import pytest
from psycopg.rows import dict_row

from tests.support import TEST_JWT_SECRET, TEST_SUPABASE_URL

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
STUB_SQL = (Path(__file__).parent / "sql" / "supabase_stub.sql").read_text(encoding="utf-8")

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SUPABASE_URL"] = TEST_SUPABASE_URL
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["OPENAI_API_KEY"] = ""
os.environ["CORS_ORIGINS"] = "http://localhost:3000"

# Importés seulement après avoir fixé l'environnement ci-dessus : app.config.get_settings()
# (en cache) ne doit jamais lire la configuration réelle (.env) pendant les tests.
from fastapi.testclient import TestClient  # noqa: E402

from app.agents.llm import get_llm  # noqa: E402
from app.main import app  # noqa: E402
from tests.db_helpers import create_user  # noqa: E402
from tests.support import FakeLLM, auth_header  # noqa: E402


def _assert_safe_test_db(url: str) -> None:
    name = urlparse(url).path.lstrip("/")
    if "test" not in name:
        raise RuntimeError("TEST_DATABASE_URL doit pointer vers une base dont le nom contient « test ».")


def _ordered_migrations() -> list[Path]:
    """Respecte les dépendances SQL même si un timestamp historique est antérieur.

    connector_oauth_flow ajoute des colonnes à connector_oauth_states et
    connector_connections : elle doit donc suivre shared_personal_connectors.
    On conserve les noms de migration déjà publiés pour ne pas casser l'historique Supabase.
    """
    paths = list(MIGRATIONS_DIR.glob("*.sql"))
    dependency_order = {
        "20261206233000_shared_personal_connectors.sql": 0,
        "20261206230500_connector_oauth_flow.sql": 1,
        "20261208200000_connector_oauth_flow_after_tables.sql": 2,
    }
    return sorted(paths, key=lambda path: (
        dependency_order.get(path.name, -1) if path.name in dependency_order else -1,
        path.name,
    ))


@pytest.fixture(scope="session")
def migrated_db_url() -> str:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL non défini : tests d'intégration ignorés")
    _assert_safe_test_db(TEST_DATABASE_URL)
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conn:
        conn.execute("drop schema if exists public cascade")
        conn.execute("create schema public")
        conn.execute("drop schema if exists auth cascade")
        conn.execute(STUB_SQL)
        for path in _ordered_migrations():
            conn.execute(path.read_text(encoding="utf-8"))
    return TEST_DATABASE_URL


TEST_TABLES = (
    "public.public_guest_usage",
    "public.billing_payments",
    "public.billing_subscriptions",
    "public.billing_plans",
    "public.agent_memories",
    "public.workspace_code_drafts",
    "public.audit_logs",
    "public.connector_credentials",
    "public.connector_oauth_states",
    "public.connector_connections",
    "public.integrations",
    "public.approvals",
    "public.tasks",
    "public.missions",
    "public.message_feedback",
    "public.message_attachments",
    "public.messages",
    "public.conversations",
    "public.memberships",
    "public.user_notifications",
    "public.recruitment_watches",
    "public.job_opportunities",
    "public.profiles",
    "public.organizations",
    "auth.users",
)


def _truncate_all(conn: psycopg.Connection) -> None:
    conn.execute(f"truncate table {', '.join(TEST_TABLES)} restart identity cascade")


@pytest.fixture
def db(migrated_db_url):
    """Connexion de test, en autocommit — comme app.db.get_conn() en production.

    Avant la v0.4, cette fixture gardait tout le test dans UNE transaction jamais
    validée (annulée à la fin), et la fixture `api` (tests/test_api.py) imitait une
    requête HTTP par une savepoint (`with db.transaction():`) à l'intérieur de cette
    transaction. Ce montage masquait un vrai problème : le code de production (v0.3)
    ouvrait une seule connexion/transaction par requête et la gardait posée pendant
    les appels IA (voir orchestrator/graph.py). Avec des savepoints, un commit()
    explicite est de toute façon refusé par psycopg (« Explicit commit() forbidden
    within a Transaction context »), donc l'ancien montage ne pouvait tout simplement
    pas exercer un correctif basé sur de vrais commits intermédiaires.

    Désormais chaque requête HTTP de test passe par le vrai get_conn() (voir la
    fixture `api`), avec de vraies connexions et de vrais commits, exactement comme
    en production — donc les commits ajoutés en v0.4 sont effectivement exercés par
    les tests, pas seulement par la relecture du code. L'isolation entre tests est
    assurée par un TRUNCATE avant chaque test plutôt que par un rollback global.
    """
    conn = psycopg.connect(migrated_db_url, row_factory=dict_row, autocommit=True)
    _truncate_all(conn)
    try:
        yield conn
    finally:
        conn.close()


class Api:
    def __init__(self, client: TestClient, db, llm_holder: dict) -> None:
        self.client = client
        self.db = db
        self.llm_holder = llm_holder

    def as_user(self, user_id, email):
        headers = auth_header(user_id, email)
        return _Bound(self.client, headers)


class _Bound:
    def __init__(self, client, headers):
        self.client = client
        self.headers = headers

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, json=None):
        return self.client.post(url, json=json, headers=self.headers)

    def patch(self, url, json=None):
        return self.client.patch(url, json=json, headers=self.headers)

    def put(self, url, json=None):
        return self.client.put(url, json=json, headers=self.headers)


@pytest.fixture
def api(db):
    """Chaque requête HTTP de test passe par le vrai get_conn() (app/db.py) : une vraie
    connexion indépendante par requête, de vrais commits, exactement comme en production.
    Seul le LLM est remplacé (FakeLLM), pour ne jamais appeler OpenAI dans les tests.
    `db` (TRUNCATE avant le test, voir plus haut) sert à préparer les données de test et,
    pour certaines assertions, à relire l'état directement. Les requêtes de deux threads
    différents passent par de vraies connexions indépendantes : les tests de concurrence
    (tests/test_concurrency.py) s'appuient directement sur cette propriété.
    """
    llm_holder = {"llm": FakeLLM()}
    app.dependency_overrides[get_llm] = lambda: llm_holder["llm"]
    try:
        with TestClient(app) as client:
            yield Api(client, db, llm_holder)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def people(db):
    """Un propriétaire, un membre, un approbateur, et un étranger sans lien avec l'organisation."""
    return {
        "owner": (create_user(db, "owner@acme.test"), "owner@acme.test"),
        "member": (create_user(db, "member@acme.test"), "member@acme.test"),
        "approver": (create_user(db, "approver@acme.test"), "approver@acme.test"),
        "outsider": (create_user(db, "outsider@other.test"), "outsider@other.test"),
    }
