"""Refresh the profile README from GitHub's public contribution calendar."""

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
REPO_COUNT_MARKER = re.compile(
    r"(?P<before><!-- public-repo-count:start -->)\d+"
    r"(?P<after><!-- public-repo-count:end -->)"
)
QUERY = """
query ($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
      }
    }
    repositories(privacy: PUBLIC, first: 1) {
      totalCount
    }
  }
}
"""


def fetch_profile_stats(token: str, username: str, year: int, now: datetime) -> tuple[int, int]:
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
        user = result["data"]["user"]
        contributions = int(user["contributionsCollection"]["contributionCalendar"]["totalContributions"])
        repositories = int(user["repositories"]["totalCount"])
        return contributions, repositories
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("GitHub GraphQL response did not include a contribution total") from error


def replace_marker(text: str, marker: re.Pattern[str], value: int) -> str:
    updated, replacements = marker.subn(lambda match: f"{match['before']}{value}{match['after']}", text, count=1)
    if replacements != 1:
        raise RuntimeError(f"Expected exactly one README marker for {marker.pattern}")
    return updated


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN")
    username = os.environ.get("PROFILE_USER", "trinhxuangiang16")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to query the GitHub GraphQL API")

    now = datetime.now(timezone.utc)
    year = now.year
    count, repository_count = fetch_profile_stats(token, username, year, now)

    readme_path = Path(__file__).resolve().parents[2] / "README.md"
    content = readme_path.read_text(encoding="utf-8")
    updated = replace_marker(content, COUNT_MARKER, count)
    updated = replace_marker(updated, YEAR_MARKER, year)
    updated = replace_marker(updated, REPO_COUNT_MARKER, repository_count)

    if updated == content:
        print(f"Public contributions and repository total are unchanged: {count}, {repository_count} in {year}.")
        return 0

    readme_path.write_text(updated, encoding="utf-8", newline="\n")
    print(f"Updated public contributions to {count} in {year}; public repositories: {repository_count}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
