"""Render Cron Job entrypoint: invoke the protected API scan and exit."""
import os
import sys

import httpx


def main() -> int:
    api_url = os.environ.get("HARMONIA_API_URL", "").rstrip("/")
    token = os.environ.get("RECRUITMENT_WATCH_TOKEN", "")
    if not api_url or not token:
        print("Missing HARMONIA_API_URL or RECRUITMENT_WATCH_TOKEN.", file=sys.stderr)
        return 2
    try:
        response = httpx.post(
            f"{api_url}/api/v1/internal/recruitment-watch/run",
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(300.0, connect=10.0),
        )
        response.raise_for_status()
        print(response.text)
        return 0
    except httpx.HTTPError as exc:
        print(f"Recruitment watch request failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
