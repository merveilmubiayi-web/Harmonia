from types import SimpleNamespace

from app.services import conversations


class _Result:
    def fetchall(self):
        return []


class _Connection:
    def __init__(self):
        self.commits = 0

    def execute(self, query, params):
        return _Result()

    def commit(self):
        self.commits += 1


class _CapturingLLM:
    def __init__(self):
        self.user = None

    def complete_json(self, *, system, user):
        self.user = user
        return {"message": "Je peux utiliser les informations de votre profil."}


def test_conversation_reply_includes_saved_professional_profile(monkeypatch):
    profile = {
        "display_name": "Merveil",
        "headline": "Développeur Full-Stack",
        "skills": ["React", "Python", "Supabase"],
    }
    monkeypatch.setattr(
        conversations.profile_service,
        "load_agent_context",
        lambda conn, actor: profile,
    )
    llm = _CapturingLLM()
    conn = _Connection()

    answer = conversations._conversation_reply(
        conn,
        SimpleNamespace(id="user-1"),
        "org-1",
        "conversation-1",
        "Bonjour, tu te souviens de mon profil ?",
        llm,
    )

    assert answer == "Je peux utiliser les informations de votre profil."
    assert '"headline": "Développeur Full-Stack"' in llm.user
    assert '"skills": ["React", "Python", "Supabase"]' in llm.user
    assert conn.commits == 1


def test_conversation_reply_returns_visible_fallback_when_model_fails(monkeypatch):
    monkeypatch.setattr(conversations.profile_service, "load_agent_context", lambda conn, actor: {})
    monkeypatch.setattr(conversations.memory_service, "load_memory_context", lambda conn, user_id, organization_id: [])

    class BrokenLLM:
        def complete_json(self, *, system, user):
            raise TimeoutError("provider stalled")

    conn = _Connection()
    answer = conversations._conversation_reply(
        conn,
        SimpleNamespace(id="user-1"),
        "org-1",
        "conversation-1",
        "Ecrit moi un CV professionnel",
        BrokenLLM(),
    )

    assert answer == "Je n'arrive pas à formuler une réponse pour le moment. Peux-tu réessayer ?"
    assert conn.commits == 1


def test_developer_job_title_is_not_an_execution_command():
    assert conversations._is_mission_request("Je suis développeur") is False
    assert conversations._is_mission_request("Trouve-moi des offres de travail") is True


def test_natural_language_creation_requests_are_missions_but_explanations_are_not():
    assert conversations._is_mission_request("Ecrit moi une lettre de motivation") is True
    assert conversations._is_mission_request("Écris-moi un CV professionnel") is True
    assert conversations._is_mission_request("Comment écrire un CV professionnel ?") is False
    assert conversations._is_mission_request("Tu peux me faire un site web ?") is True
    assert conversations._is_mission_request("Je voudrais une application mobile") is True
    assert conversations._is_mission_request("J'aimerais un site web") is True
    assert conversations._is_mission_request("Can you build a website?") is True
    assert conversations._is_mission_request("Comment créer un site web ?") is False
    assert conversations._is_mission_request("Peux-tu me dire comment créer un site ?") is False
    assert conversations._is_mission_request("Est-ce qu'il peut créer un site web ?") is False
    assert conversations._is_mission_request("Peux-tu créer un site web ?") is True
