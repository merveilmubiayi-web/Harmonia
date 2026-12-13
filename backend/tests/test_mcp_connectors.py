import sys
from types import SimpleNamespace
from uuid import uuid4

from app.agents import mcp_connectors


class FakeFastMCP:
    def __init__(self, name):
        self.name = name
        self.tools = {}

    def tool(self, *, name, description, annotations):
        def register(fn):
            self.tools[name] = {
                "fn": fn,
                "description": description,
                "annotations": annotations,
            }
            return fn
        return register


def test_tenant_server_exposes_supported_oauth_read_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))

    server = mcp_connectors.build_tenant_mcp_server(
        ["google_drive", "gmail", "linkedin", "github"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    )

    assert server is fake
    assert set(server.tools) == {
        "google_drive_search",
        "gmail_search",
        "github_search",
        "linkedin_profile",
    }
    assert server.tools["linkedin_profile"]["fn"].__code__.co_argcount == 0
    assert "profil LinkedIn" in server.tools["linkedin_profile"]["description"]
    for item in server.tools.values():
        assert item["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
        }
        assert "lecture seule" in item["description"] or "profil LinkedIn" in item["description"]


def test_tenant_server_returns_none_when_no_provider_is_supported(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    assert mcp_connectors.build_tenant_mcp_server(
        ["e2b", "postgres_readonly"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    ) is None


def test_tenant_server_exposes_api_key_mcp_tools(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    server = mcp_connectors.build_tenant_mcp_server(
        ["tavily", "firecrawl", "serper", "apollo", "linear", "stripe", "flutterwave", "paystack", "hunter", "resend", "jira", "ayrshare"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    )
    assert server is fake
    assert set(server.tools) == {
        "tavily_search", "firecrawl_search", "serper_search", "apollo_search", "linear_search",
        "stripe_search", "flutterwave_search", "paystack_search", "hunter_search", "resend_search", "jira_search", "ayrshare_profile"
    }
    assert all(item["annotations"]["readOnlyHint"] is True for item in server.tools.values())
    assert all(item["annotations"]["destructiveHint"] is False for item in server.tools.values())


def test_jira_and_ayrshare_tools_are_registered_as_read_only(monkeypatch):
    fake = FakeFastMCP("unused")
    monkeypatch.setitem(sys.modules, "fastmcp", SimpleNamespace(FastMCP=lambda name: fake))
    server = mcp_connectors.build_tenant_mcp_server(
        ["jira", "ayrshare"],
        actor=SimpleNamespace(id=uuid4(), email="member@example.test"),
        organization_id=uuid4(),
    )
    assert set(server.tools) == {"jira_search", "ayrshare_profile"}
    assert server.tools["ayrshare_profile"]["fn"].__code__.co_argcount == 0
    assert all(item["annotations"]["readOnlyHint"] is True for item in server.tools.values())
    assert all(item["annotations"]["destructiveHint"] is False for item in server.tools.values())


def test_jira_provider_search_uses_atlassian_cloud_and_basic_auth(monkeypatch):
    import json
    from app.services import connectors

    calls = {}
    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return {"issues": [{"key": "OPS-7", "fields": {"summary": "Incident", "status": {"name": "Open"}}}]}
    class Client:
        def __init__(self, **kwargs):
            calls["auth"] = kwargs.get("auth")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def get(self, url, params):
            calls["url"] = url
            calls["params"] = params
            return Response()
    monkeypatch.setattr(connectors.httpx, "Client", Client)
    credential = json.dumps({
        "site_url": "https://example.atlassian.net",
        "email": "member@example.test",
        "api_token": "secret-api-token",
    })
    result = connectors._provider_search("jira", credential, 'bug "urgent"')
    assert calls["auth"] == ("member@example.test", "secret-api-token")
    assert calls["url"] == "https://example.atlassian.net/rest/api/3/search/jql"
    assert calls["params"]["maxResults"] == 5
    assert "text ~" in calls["params"]["jql"]
    assert result[0]["title"] == "OPS-7 Incident"
    assert result[0]["url"] == "https://example.atlassian.net/browse/OPS-7"


def test_ayrshare_profile_search_is_read_only_and_scoped(monkeypatch):
    import json
    from app.services import connectors

    calls = {}
    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return {"activeSocialAccounts": ["linkedin", "instagram"]}
    class Client:
        def __init__(self, **kwargs):
            calls["headers"] = kwargs.get("headers")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def get(self, url):
            calls["url"] = url
            return Response()
    monkeypatch.setattr(connectors.httpx, "Client", Client)
    credential = json.dumps({"api_key": "ayrshare-secret", "profile_key": "profile-secret"})
    result = connectors._provider_search("ayrshare", credential, "profile")
    assert calls["url"] == "https://api.ayrshare.com/api/user"
    assert calls["headers"]["Authorization"] == "Bearer ayrshare-secret"
    assert calls["headers"]["Profile-Key"] == "profile-secret"
    assert "linkedin" in result[0]["excerpt"]
    assert "instagram" in result[0]["excerpt"]


def test_github_agent_search_reads_repository_context_and_skips_secret_files(monkeypatch):
    import base64
    from app.services import connectors

    calls = []
    def encoded(value):
        return base64.b64encode(value.encode("utf-8")).decode("ascii")

    def fake_get(token, path, params=None):
        calls.append((path, params))
        if path == "/repos/merveilmubiayi-web/Harmonia":
            return {
                "full_name": "merveilmubiayi-web/Harmonia",
                "html_url": "https://github.com/merveilmubiayi-web/Harmonia",
                "description": "Multi-agent workspace",
                "default_branch": "main",
                "language": "Python",
            }
        if path.endswith("/git/trees/main"):
            return {"tree": [
                {"path": ".env", "type": "blob", "size": 100},
                {"path": "package.json", "type": "blob", "size": 100},
                {"path": "src/app/page.tsx", "type": "blob", "size": 200},
                {"path": "README.md", "type": "blob", "size": 100},
                {"path": "node_modules/pkg/index.js", "type": "blob", "size": 100},
            ]}
        if path.endswith("/readme"):
            return {"encoding": "base64", "content": encoded("# Harmonia\nApplication multi-agent.")}
        if path.endswith("/contents/package.json"):
            return {"encoding": "base64", "content": encoded('{"scripts":{"test":"vitest"}}')}
        if path.endswith("/contents/src/app/page.tsx"):
            return {"encoding": "base64", "content": encoded("export default function Page(){ return <main>Harmonia</main> }")}
        raise AssertionError(f"Unexpected GitHub API path: {path}")

    monkeypatch.setattr(connectors, "_github_api_get", fake_get)
    results = connectors._provider_search(
        "github",
        "github-access-token",
        "Analyse le dépôt merveilmubiayi-web/Harmonia",
    )

    assert len(results) == 1
    assert results[0]["title"] == "Analyse du dépôt GitHub merveilmubiayi-web/Harmonia"
    assert "Application multi-agent" in results[0]["excerpt"]
    assert "package.json" in results[0]["excerpt"]
    assert "vitest" in results[0]["excerpt"]
    assert "src/app/page.tsx" in results[0]["excerpt"]
    assert "Harmonia</main>" in results[0]["excerpt"]
    assert all(".env" not in path for path, _ in calls if "/contents/" in path)
    assert all("node_modules" not in path for path, _ in calls)



def test_github_repository_audit_reads_critical_files_and_reports_evidence(monkeypatch):
    import base64
    from app.services import connectors

    def encoded(value):
        return base64.b64encode(value.encode("utf-8")).decode("ascii")

    critical = {
        "backend/app/auth.py": "AUTHENTICATION_SOURCE_MARKER",
        "backend/app/permissions.py": "PERMISSIONS_SOURCE_MARKER",
        "backend/app/agents/base.py": "AGENT_BASE_SOURCE_MARKER",
        "backend/app/agents/factory.py": "AGENT_FACTORY_SOURCE_MARKER",
        "backend/app/agents/llm.py": "AGENT_LLM_SOURCE_MARKER",
        "backend/app/routes.py": "API_ROUTES_SOURCE_MARKER",
        "backend/tests/conftest.py": "PYTEST_FIXTURE_SOURCE_MARKER",
        ".github/workflows/backend-ci.yml": "CI_WORKFLOW_SOURCE_MARKER",
        "supabase/migrations/20261212090000_schema.sql": "SUPABASE_MIGRATION_SOURCE_MARKER",
        "frontend/package.json": '{"scripts":{"build":"next build"}}',
    }
    paths = [
        {"path": path, "type": "blob", "size": len(value)}
        for path, value in critical.items()
    ]
    calls = []

    def fake_get(token, path, params=None):
        calls.append(path)
        if path == "/repos/acme/product":
            return {
                "full_name": "acme/product",
                "html_url": "https://github.com/acme/product",
                "default_branch": "main",
                "language": "Python",
            }
        if path.endswith("/readme"):
            raise connectors.HTTPException(status_code=403, detail="README unavailable")
        if path.endswith("/git/trees/main"):
            return {"tree": paths, "truncated": False}
        prefix = "/repos/acme/product/contents/"
        if path.startswith(prefix):
            file_path = path[len(prefix):]
            if file_path in critical:
                return {"encoding": "base64", "content": encoded(critical[file_path])}
        raise AssertionError(f"Unexpected GitHub API path: {path}")

    monkeypatch.setattr(connectors, "_github_api_get", fake_get)
    result = connectors._github_agent_search(
        "github-access-token",
        "Analyse le dépôt acme/product",
    )[0]
    excerpt = result["excerpt"]

    for marker in (
        "AUTHENTICATION_SOURCE_MARKER",
        "PERMISSIONS_SOURCE_MARKER",
        "AGENT_BASE_SOURCE_MARKER",
        "AGENT_FACTORY_SOURCE_MARKER",
        "AGENT_LLM_SOURCE_MARKER",
        "API_ROUTES_SOURCE_MARKER",
        "PYTEST_FIXTURE_SOURCE_MARKER",
        "CI_WORKFLOW_SOURCE_MARKER",
        "SUPABASE_MIGRATION_SOURCE_MARKER",
    ):
        assert marker in excerpt
    assert "README: échec de lecture (HTTP 403)" in excerpt
    assert "FICHIERS lus" not in excerpt
    assert "Fichiers lus:" in excerpt
    assert "tree_truncated=False" in excerpt
    assert all(".env" not in path for path in calls)
    assert all("connector" not in path or "/contents/" not in path for path in calls)


def test_github_repository_audit_marks_truncated_tree_as_incomplete(monkeypatch):
    import base64
    from app.services import connectors

    def encoded(value):
        return base64.b64encode(value.encode("utf-8")).decode("ascii")

    def fake_get(token, path, params=None):
        if path == "/repos/acme/product":
            return {
                "full_name": "acme/product",
                "html_url": "https://github.com/acme/product",
                "default_branch": "main",
            }
        if path.endswith("/readme"):
            return {"encoding": "base64", "content": encoded("# Product")}
        if path.endswith("/git/trees/main"):
            return {"tree": [{"path": "README.md", "type": "blob", "size": 20}], "truncated": True}
        raise AssertionError(f"Unexpected GitHub API path: {path}")

    monkeypatch.setattr(connectors, "_github_api_get", fake_get)
    result = connectors._github_agent_search("github-access-token", "Analyse acme/product")[0]
    excerpt = result["excerpt"]

    assert "tree_truncated=True" in excerpt
    assert "GitHub a tronqué l'arborescence récursive" in excerpt
    assert "aucune conclusion d'absence de fichier" in excerpt
    assert "Fichiers lus: aucun" in excerpt
