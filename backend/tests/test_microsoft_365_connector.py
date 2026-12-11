from app.services import connectors


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeGraphClient:
    def __init__(self, *args, **kwargs):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url.endswith("/me/messages"):
            return FakeResponse({"value": [{
                "subject": "Budget 2027",
                "from": {"emailAddress": {"address": "finance@example.com"}},
                "bodyPreview": "Prévisions annuelles",
                "webLink": "https://outlook.office.com/mail/id",
            }]})
        if "/drive/root/search(" in url:
            return FakeResponse({"value": [{
                "name": "Budget.xlsx",
                "webUrl": "https://onedrive.live.com/file",
                "lastModifiedDateTime": "2026-12-01",
                "file": {},
            }]})
        if url.endswith("/me/calendarView"):
            return FakeResponse({"value": [
                {
                    "subject": "Réunion budget",
                    "start": {"dateTime": "2026-12-10T10:00:00Z"},
                    "location": {"displayName": "Kinshasa"},
                    "bodyPreview": "Validation budget 2027",
                    "webLink": "https://outlook.office.com/calendar/id",
                },
                {
                    "subject": "Déjeuner",
                    "start": {"dateTime": "2026-12-11T12:00:00Z"},
                    "location": {"displayName": "Gombe"},
                    "bodyPreview": "Pause",
                    "webLink": "https://outlook.office.com/calendar/other",
                },
            ]})
        raise AssertionError(f"Unexpected Graph endpoint: {url}")


def test_microsoft_365_searches_mail_onedrive_and_calendar(monkeypatch):
    client = FakeGraphClient()
    monkeypatch.setattr(connectors.httpx, "Client", lambda *a, **kw: client)

    results = connectors._provider_search("microsoft_365", "fake-token", "budget")

    assert [item["title"] for item in results] == [
        "Budget 2027",
        "Budget.xlsx",
        "Réunion budget",
    ]
    assert all(item["url"] for item in results)
    mail_call = next(call for call in client.calls if call[0].endswith("/me/messages"))
    assert mail_call[1]["headers"]["ConsistencyLevel"] == "eventual"
    assert any("/drive/root/search(" in call[0] for call in client.calls)
    assert any(call[0].endswith("/me/calendarView") for call in client.calls)


def test_microsoft_365_catalog_has_read_only_scopes():
    provider = next(item for item in connectors.list_catalog() if item["provider"] == "microsoft_365")
    assert provider["actions"] == ["search", "read"]
    assert {"Mail.Read", "Files.Read.All", "Calendars.Read"} <= set(provider["scopes"])
