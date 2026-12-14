"""GitHub Issues client: the external ticketing system for creating and checking tickets."""
import os
from typing import Optional

import httpx

GITHUB_API = "https://api.github.com"


class TicketAPIError(Exception):
    """The ticketing API failed or could not be reached."""


class GitHubTickets:
    def __init__(
        self,
        repo: Optional[str] = None,
        token: Optional[str] = None,
        client: Optional[httpx.Client] = None,
    ):
        self.repo = repo or os.environ["GITHUB_REPO"]  # e.g. "your-username/smartdesk-tickets"
        token = token or os.environ["GITHUB_TOKEN"]
        self.client = client or httpx.Client(
            timeout=10,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    def _request(self, method: str, url: str, **kwargs):
        try:
            response = self.client.request(method, url, **kwargs)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TicketAPIError(str(exc)) from exc

    def create(self, title: str, body: str, category: str) -> dict:
        data = self._request(
            "POST",
            f"{GITHUB_API}/repos/{self.repo}/issues",
            json={"title": title, "body": body, "labels": [category]},
        )
        return {"id": data["number"], "url": data["html_url"]}

    def get(self, number: int) -> dict:
        issue = self._request("GET", f"{GITHUB_API}/repos/{self.repo}/issues/{number}")
        comments = self._request(
            "GET",
            f"{GITHUB_API}/repos/{self.repo}/issues/{number}/comments",
            params={"per_page": 100},
        )
        labels = {label["name"] for label in issue.get("labels", [])}
        if issue["state"] == "closed":
            status = "Closed"
        elif "in-progress" in labels:
            status = "In Progress"  # add this label on GitHub to show work has started
        else:
            status = "Open"
        latest = comments[-1]["body"] if comments else ""
        return {
            "id": issue["number"],
            "title": issue["title"],
            "status": status,
            "url": issue["html_url"],
            "latest_comment": latest[:300],
        }
