import json

import httpx
import pytest

from smartdesk.tickets import GitHubTickets, TicketAPIError

REPO = "me/smartdesk-tickets"


def make(handler):
    transport = httpx.MockTransport(handler)
    return GitHubTickets(repo=REPO, token="test-token", client=httpx.Client(transport=transport))


def test_create_posts_issue_with_label_and_returns_id():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            201,
            json={"number": 7, "html_url": "https://github.com/me/smartdesk-tickets/issues/7"},
        )

    ticket = make(handler).create("Monitor issue", "Details", "it")

    assert ticket == {"id": 7, "url": "https://github.com/me/smartdesk-tickets/issues/7"}
    assert seen["path"] == f"/repos/{REPO}/issues"
    assert seen["body"] == {"title": "Monitor issue", "body": "Details", "labels": ["it"]}


def test_create_wraps_server_errors():
    client = make(lambda request: httpx.Response(500, json={"message": "boom"}))
    with pytest.raises(TicketAPIError):
        client.create("t", "b", "it")


def test_get_reports_closed_issue_and_latest_comment():
    def handler(request):
        if request.url.path.endswith("/comments"):
            return httpx.Response(200, json=[{"body": "First"}, {"body": "Replacement ordered."}])
        return httpx.Response(200, json={
            "number": 7, "title": "Monitor issue", "state": "closed",
            "html_url": "https://github.com/x/y/issues/7", "labels": [],
        })

    ticket = make(handler).get(7)

    assert ticket["status"] == "Closed"
    assert ticket["latest_comment"] == "Replacement ordered."


def test_get_reports_in_progress_label():
    def handler(request):
        if request.url.path.endswith("/comments"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={
            "number": 8, "title": "VPN", "state": "open",
            "html_url": "https://github.com/x/y/issues/8", "labels": [{"name": "in-progress"}],
        })

    assert make(handler).get(8)["status"] == "In Progress"
