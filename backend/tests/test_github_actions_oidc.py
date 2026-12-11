from app.services.recruitment_watch import validate_github_actions_claims


def valid_claims():
    return {
        "repository": "merveilmubiayi-web/Harmonia",
        "ref": "refs/heads/main",
        "workflow_ref": "merveilmubiayi-web/Harmonia/.github/workflows/recruitment-watch.yml@refs/heads/main",
        "event_name": "schedule",
    }


def test_github_oidc_accepts_only_the_production_schedule_workflow():
    assert validate_github_actions_claims(valid_claims()) is True


def test_github_oidc_rejects_other_repository_or_branch():
    claims = valid_claims()
    claims["repository"] = "someone-else/Harmonia"
    assert validate_github_actions_claims(claims) is False

    claims = valid_claims()
    claims["ref"] = "refs/heads/feature"
    assert validate_github_actions_claims(claims) is False


def test_github_oidc_rejects_pull_request_event():
    claims = valid_claims()
    claims["event_name"] = "pull_request"
    assert validate_github_actions_claims(claims) is False
