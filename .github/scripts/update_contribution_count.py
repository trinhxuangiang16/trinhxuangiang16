"""Refresh the profile contribution total in theme-aware snapshot SVGs."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


GRAPHQL_URL = "https://api.github.com/graphql"
COUNT_MARKER = re.compile(
    r"(?P<before><!-- contribution-count:start -->)\d+"
    r"(?P<after><!-- contribution-count:end -->)"
)
YEAR_MARKER = re.compile(
    r"(?P<before><!-- contribution-year:start -->)\d{4}"
    r"(?P<after><!-- contribution-year:end -->)"
)
VERSION_MARKER = re.compile(
    r"(?P<prefix>profile-stats-(?:light|dark)\.svg\?v=)\d{4}-\d+"
)
QUERY = """
query ($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
      }
    }
  }
}
"""


def fetch_public_contributions(token: str, username: str, year: int, now: datetime) -> int:
    payload = {
        "query": QUERY,
        "variables": {
            "login": username,
            "from": f"{year}-01-01T00:00:00Z",
            "to": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        },
    }
    request = Request(
        GRAPHQL_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "trinhxuangiang16-profile-readme",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as error:
        raise RuntimeError(f"GitHub GraphQL request failed: {error}") from error

    if result.get("errors"):
        messages = "; ".join(item.get("message", "Unknown GraphQL error") for item in result["errors"])
        raise RuntimeError(f"GitHub GraphQL returned an error: {messages}")

    try:
        return int(
            result["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
        )
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("GitHub GraphQL response did not include a contribution total") from error


def replace_markers(text: str, marker: re.Pattern[str], value: int) -> str:
    updated, replacements = marker.subn(lambda match: f"{match['before']}{value}{match['after']}", text)
    if replacements == 0:
        raise RuntimeError(f"Could not find README/SVG markers for {marker.pattern}")
    return updated


def replace_version(text: str, version: str) -> str:
    updated, replacements = VERSION_MARKER.subn(lambda match: f"{match['prefix']}{version}", text)
    if replacements == 0:
        raise RuntimeError("Could not find profile snapshot image version URLs in README.md")
    return updated


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN")
    username = os.environ.get("PROFILE_USER", "trinhxuangiang16")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to query the GitHub GraphQL API")

    now = datetime.now(timezone.utc)
    year = now.year
    count = fetch_public_contributions(token, username, year, now)

    repository_root = Path(__file__).resolve().parents[2]
    files = [
        repository_root / "README.md",
        repository_root / "assets/profile-stats-light.svg",
        repository_root / "assets/profile-stats-dark.svg",
    ]
    updates: dict[Path, str] = {}
    for path in files:
        original = path.read_text(encoding="utf-8")
        if path.name == "README.md":
            updated = replace_version(original, f"{year}-{count}")
        else:
            updated = replace_markers(original, COUNT_MARKER, count)
            updated = replace_markers(updated, YEAR_MARKER, year)
        if updated != original:
            updates[path] = updated

    if not updates:
        print(f"Public contribution total is unchanged: {count} in {year}.")
        return 0

    for path, content in updates.items():
        path.write_text(content, encoding="utf-8", newline="\n")
    print(f"Updated the public contribution display to {count} in {year}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
