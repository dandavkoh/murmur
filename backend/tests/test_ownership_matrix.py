"""Every route containing {meeting_id}: a foreign user gets 404, with cookie AND with token."""

import pytest
from conftest import login

from app.main import create_app

UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"

# (method, route template, request kwargs). Add a row for every new meeting route.
MATRIX = [
    ("GET", "/api/meetings/{meeting_id}", {}),
    ("PATCH", "/api/meetings/{meeting_id}", {"json": {"title": "hijacked"}}),
    ("DELETE", "/api/meetings/{meeting_id}", {}),
    ("GET", "/api/meetings/{meeting_id}/parts/{part}", {}),
    ("PUT", "/api/meetings/{meeting_id}/parts/{part}/chunks/{seq}", {"content": b"x"}),
    ("POST", "/api/meetings/{meeting_id}/finish", {}),
    ("GET", "/api/meetings/{meeting_id}/transcript", {}),
    ("GET", "/api/meetings/{meeting_id}/audio", {}),
    ("POST", "/api/meetings/{meeting_id}/retry", {}),
    ("GET", "/api/meetings/{meeting_id}/events", {}),
    ("GET", "/api/meetings/{meeting_id}/speakers", {}),
    ("PUT", "/api/meetings/{meeting_id}/speakers", {"json": {"speakers": []}}),
    ("GET", "/api/meetings/{meeting_id}/summary", {}),
    ("POST", "/api/meetings/{meeting_id}/summary/regenerate", {}),
    ("GET", "/api/meetings/{meeting_id}/summary.pdf", {}),
    ("POST", "/api/meetings/{meeting_id}/email", {}),
    ("GET", "/api/meetings/{meeting_id}/shares", {}),
    ("POST", "/api/meetings/{meeting_id}/shares", {"json": {"username": "bob"}}),
    ("DELETE", "/api/meetings/{meeting_id}/shares/{username}", {}),
]


def test_matrix_covers_every_meeting_route():
    routes = {
        (method.upper(), path)
        for path, ops in create_app().openapi()["paths"].items()
        if "{meeting_id}" in path
        for method in ops
    }
    assert routes == {(m, p) for m, p, _ in MATRIX}


def _as_bob(client, mode: str) -> dict[str, str]:
    login(client, "bob")
    if mode == "cookie":
        return {}
    token = client.post("/api/me/tokens", json={"name": "t"}).json()["token"]
    client.cookies.clear()  # from here on ONLY the bearer token authenticates
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("mode", ["cookie", "token"])
@pytest.mark.parametrize(("method", "template", "kwargs"), MATRIX)
def test_foreign_and_unknown_meetings_are_404(client, method, template, kwargs, mode):
    login(client, "alice")
    mid = client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"}).json()["id"]
    headers = _as_bob(client, mode)

    for target in (mid, UNKNOWN_ID):
        url = template.format(meeting_id=target, part=0, seq=0, username="bob")
        r = client.request(method, url, headers=headers, **kwargs)
        assert r.status_code == 404, f"{method} {url} -> {r.status_code}"
        assert r.json()["detail"]["code"] == "meeting_not_found"

    # the owner's meeting is untouched
    login(client, "alice")
    assert client.get(f"/api/meetings/{mid}").json()["title"] != "hijacked"


@pytest.mark.parametrize("mode", ["cookie", "token"])
def test_list_only_contains_own_meetings(client, mode):
    login(client, "alice")
    client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"})
    headers = _as_bob(client, mode)
    assert client.get("/api/meetings", headers=headers).json()["items"] == []
