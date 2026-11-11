"""Read-only sharing: who sees what, who may change what, revoke, SHARING_ENABLED."""

import asyncio

import pytest
from conftest import login
from sqlmodel import Session, select
from test_ownership_matrix import MATRIX
from test_speakers import _alice_id, make_meeting

from app.config import get_settings
from app.db import get_engine
from app.models import MeetingShare, User

# Read routes a viewer may use; `events` is left out because it streams forever.
VIEWER_READS = {
    ("GET", "/api/meetings/{meeting_id}"),
    ("GET", "/api/meetings/{meeting_id}/transcript"),
    ("GET", "/api/meetings/{meeting_id}/audio"),
    ("GET", "/api/meetings/{meeting_id}/speakers"),
    ("GET", "/api/meetings/{meeting_id}/summary"),
    ("GET", "/api/meetings/{meeting_id}/summary.pdf"),
    ("POST", "/api/meetings/{meeting_id}/email"),
}
SKIPPED = {
    ("GET", "/api/meetings/{meeting_id}/events"),
    ("DELETE", "/api/meetings/{meeting_id}/shares/{username}"),  # own rules, tested below
}


def code(r) -> str:
    return r.json()["detail"]["code"]


def shared_meeting(client, with_user: str = "bob") -> str:
    """Alice's meeting, shared with `with_user`; leaves Alice logged in."""
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    r = client.post(f"/api/meetings/{mid}/shares", json={"username": with_user})
    assert r.status_code == 201, r.text
    return mid


def as_user(client, name: str, mode: str = "cookie") -> dict[str, str]:
    login(client, name)
    if mode == "cookie":
        return {}
    token = client.post("/api/me/tokens", json={"name": "t"}).json()["token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def carol(monkeypatch):
    monkeypatch.setattr(get_settings(), "dev_users", "alice:alice,bob:bob,carol:carol")


def test_share_with_a_user_who_never_logged_in(client):
    mid = shared_meeting(client)
    with Session(get_engine()) as db:
        bob = db.exec(select(User).where(User.username == "bob")).one()
        assert bob.display_name == "Bob" and bob.last_login_at is None
    shares = client.get(f"/api/meetings/{mid}/shares").json()
    assert [(s["username"], s["display_name"]) for s in shares] == [("bob", "Bob")]
    assert client.get(f"/api/meetings/{mid}").json()["role"] == "owner"

    as_user(client, "bob")
    (item,) = client.get("/api/meetings").json()["items"]
    assert (item["id"], item["role"], item["owner_name"]) == (mid, "viewer", "Alice")
    assert client.get(f"/api/meetings/{mid}").json()["role"] == "viewer"


def test_share_is_idempotent_and_validated(client):
    mid = shared_meeting(client)
    url = f"/api/meetings/{mid}/shares"
    assert client.post(url, json={"username": " BOB "}).status_code == 201
    assert len(client.get(url).json()) == 1
    assert code(client.post(url, json={"username": "alice"})) == "share_with_self"
    assert code(client.post(url, json={"username": "ghost"})) == "user_not_found"


@pytest.mark.parametrize("mode", ["cookie", "token"])
def test_viewer_can_read_but_not_change(client, mode):
    mid = shared_meeting(client)
    headers = as_user(client, "bob", mode)
    for method, template, kwargs in MATRIX:
        if (method, template) in SKIPPED:
            continue
        url = template.format(meeting_id=mid, part=0, seq=0)
        r = client.request(method, url, headers=headers, **kwargs)
        hidden = r.status_code == 404 and code(r) == "meeting_not_found"
        if (method, template) in VIEWER_READS:
            assert not hidden, f"{method} {url} -> {r.status_code}"
        else:
            assert hidden, f"{method} {url} -> {r.status_code}"


def test_owner_revokes_and_viewer_can_leave(client, carol):
    mid = shared_meeting(client)
    client.post(f"/api/meetings/{mid}/shares", json={"username": "carol"})
    assert client.delete(f"/api/meetings/{mid}/shares/bob").status_code == 204
    assert code(client.delete(f"/api/meetings/{mid}/shares/bob")) == "share_not_found"

    as_user(client, "bob")
    assert code(client.get(f"/api/meetings/{mid}")) == "meeting_not_found"

    as_user(client, "carol")
    assert code(client.delete(f"/api/meetings/{mid}/shares/alice")) == "share_not_found"
    assert client.delete(f"/api/meetings/{mid}/shares/carol").status_code == 204
    assert client.get("/api/meetings").json()["items"] == []


def test_viewer_cannot_revoke_other_viewers(client, carol):
    mid = shared_meeting(client)
    client.post(f"/api/meetings/{mid}/shares", json={"username": "carol"})
    as_user(client, "carol")
    assert code(client.delete(f"/api/meetings/{mid}/shares/bob")) == "share_not_found"
    login(client)
    assert len(client.get(f"/api/meetings/{mid}/shares").json()) == 2


def test_sharing_disabled_hides_shares_without_deleting_them(client, monkeypatch):
    mid = shared_meeting(client)
    monkeypatch.setattr(get_settings(), "sharing_enabled", False)
    assert code(client.get(f"/api/meetings/{mid}/shares")) == "sharing_disabled"
    assert code(client.post(f"/api/meetings/{mid}/shares", json={"username": "bob"})) == (
        "sharing_disabled"
    )
    assert client.get("/api/config").json()["sharing_enabled"] is False

    as_user(client, "bob")
    assert client.get("/api/meetings").json()["items"] == []
    assert code(client.get(f"/api/meetings/{mid}")) == "meeting_not_found"

    monkeypatch.setattr(get_settings(), "sharing_enabled", True)
    assert client.get(f"/api/meetings/{mid}").status_code == 200


def test_deleting_the_meeting_removes_its_shares(client):
    mid = shared_meeting(client)
    assert client.delete(f"/api/meetings/{mid}").status_code == 204
    with Session(get_engine()) as db:
        assert db.exec(select(MeetingShare)).all() == []


async def test_revoke_ends_a_running_event_stream(client, monkeypatch):
    from app.routes.meetings import event_stream

    mid = shared_meeting(client)
    with Session(get_engine()) as db:
        bob = db.exec(select(User).where(User.username == "bob")).one()
    monkeypatch.setattr("app.routes.meetings.SSE_HEARTBEAT_S", 0.05)
    stream = event_stream(mid, bob.id)
    await anext(stream)  # status snapshot
    assert await asyncio.wait_for(anext(stream), 1) == ": ping\n\n"
    assert client.delete(f"/api/meetings/{mid}/shares/bob").status_code == 204
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), 1)
