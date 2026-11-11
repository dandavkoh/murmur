import logging
from datetime import timedelta

import pytest
from conftest import login
from ldap3 import MOCK_SYNC, Connection, Server
from sqlmodel import Session, select

from app import auth
from app.config import get_settings
from app.db import get_engine
from app.deps import OwnedMeeting
from app.models import ApiToken, Meeting, MeetingSource, MeetingStatus, User, utcnow


def err_code(response) -> str:
    return response.json()["detail"]["code"]


def make_token(client, name="Pi", **body) -> dict:
    r = client.post("/api/me/tokens", json={"name": name, **body})
    assert r.status_code == 201, r.text
    return r.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- dev login & session ----------------------------------------------------------------


def test_dev_login_sets_httponly_cookie_and_me_works(client):
    r = login(client, "Alice", "alice")  # username is case-insensitive
    assert r.status_code == 200
    assert r.json() == {"username": "alice", "display_name": "Alice", "email": None}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/auth/me").json()["username"] == "alice"


def test_cookie_is_secure_unless_localhost(client):
    body = {"username": "alice", "password": "alice"}
    r = client.post("/api/auth/login", json=body, headers={"host": "murmur.example.com"})
    assert "secure" in r.headers["set-cookie"].lower()
    r = client.post("/api/auth/login", json=body, headers={"host": "localhost:8000"})
    assert "secure" not in r.headers["set-cookie"].lower()


def test_wrong_password_is_401_with_uniform_error(client):
    r = login(client, "alice", "nope")
    assert r.status_code == 401
    assert r.json() == {
        "detail": {
            "code": "invalid_credentials",
            "message": "Benutzername oder Passwort ist falsch.",
        }
    }


def test_unknown_user_looks_like_wrong_password(client):
    assert err_code(login(client, "mallory", "x")) == "invalid_credentials"


def test_login_locks_after_five_failures_then_recovers(client, monkeypatch):
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert login(client, "alice", "bad").status_code == 401
    locked = login(client, "alice")  # correct password, still locked
    assert locked.status_code == 429 and err_code(locked) == "too_many_attempts"
    assert login(client, "bob").status_code == 200  # other users unaffected
    real = auth.time.monotonic()
    monkeypatch.setattr(auth.time, "monotonic", lambda: real + auth.LOGIN_LOCK_SECONDS + 1)
    assert login(client, "alice").status_code == 200


def test_me_without_credentials_is_401(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and err_code(r) == "not_authenticated"


def test_logout_clears_cookie(client):
    login(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_tampered_or_expired_session_is_401(client):
    client.cookies.set(auth.SESSION_COOKIE, "garbage")
    assert err_code(client.get("/api/auth/me")) == "session_invalid"
    expired = auth.jwt.encode(
        {"sub": "alice", "iss": auth.JWT_ISSUER, "exp": utcnow() - timedelta(seconds=5)},
        get_settings().session_secret,
        algorithm=auth.JWT_ALGORITHM,
    )
    client.cookies.set(auth.SESSION_COOKIE, expired)
    assert client.get("/api/auth/me").status_code == 401


def test_passwords_and_tokens_never_logged(client, caplog):
    caplog.set_level(logging.DEBUG)
    login(client, "alice", "alice-pw-wrong")
    login(client)
    token = make_token(client)["token"]
    client.get("/api/auth/me", headers=bearer(token))
    assert "alice-pw-wrong" not in caplog.text
    assert token not in caplog.text


# --- API tokens -------------------------------------------------------------------------


def test_token_roundtrip_acts_as_owner_without_cookie(client):
    login(client)
    created = make_token(client)
    assert created["token"].startswith("mur_") and len(created["token"]) == 4 + 43
    assert created["prefix"] == created["token"][:8]
    client.cookies.clear()
    r = client.get("/api/auth/me", headers=bearer(created["token"]))
    assert r.status_code == 200 and r.json()["username"] == "alice"


def test_only_hash_is_stored_and_plaintext_not_listed(client):
    login(client)
    created = make_token(client)
    with Session(get_engine()) as s:
        row = s.exec(select(ApiToken)).one()
    assert row.token_hash == auth.hash_api_token(created["token"])
    assert created["token"] not in [str(v) for v in row.model_dump().values()]
    listed = client.get("/api/me/tokens").json()
    assert len(listed) == 1 and "token" not in listed[0]


def test_revoked_token_is_401(client):
    login(client)
    created = make_token(client)
    assert client.delete(f"/api/me/tokens/{created['id']}").status_code == 204
    client.cookies.clear()
    r = client.get("/api/auth/me", headers=bearer(created["token"]))
    assert r.status_code == 401 and err_code(r) == "token_invalid"


def test_expired_token_is_401(client):
    login(client)
    created = make_token(client)
    with Session(get_engine()) as s:
        row = s.exec(select(ApiToken)).one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        s.add(row)
        s.commit()
    client.cookies.clear()
    r = client.get("/api/auth/me", headers=bearer(created["token"]))
    assert r.status_code == 401 and err_code(r) == "token_expired"


def test_token_lifetime_is_capped(client):
    login(client)
    r = client.post(
        "/api/me/tokens",
        json={"name": "x", "expires_in_days": get_settings().api_token_max_days + 1},
    )
    assert r.status_code == 422 and err_code(r) == "invalid_expiry"


def test_cannot_revoke_foreign_token(client):
    login(client, "alice")
    created = make_token(client)
    client.cookies.clear()
    login(client, "bob")
    r = client.delete(f"/api/me/tokens/{created['id']}")
    assert r.status_code == 404 and err_code(r) == "token_not_found"
    assert client.get("/api/me/tokens").json() == []


def _age_ad_check(hours: int) -> None:
    with Session(get_engine()) as s:
        user = s.exec(select(User)).one()
        user.ad_checked_at = utcnow() - timedelta(hours=hours)
        s.add(user)
        s.commit()


def test_disabled_ad_account_token_is_401_after_recheck(client, monkeypatch):
    login(client)
    headers = bearer(make_token(client)["token"])
    client.cookies.clear()
    monkeypatch.setattr(auth, "account_active", lambda _u: False)

    assert client.get("/api/auth/me", headers=headers).status_code == 200  # checked <24h ago
    _age_ad_check(25)
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 401 and err_code(r) == "account_disabled"


def test_active_account_is_rechecked_at_most_every_24h(client, monkeypatch):
    login(client)
    headers = bearer(make_token(client)["token"])
    client.cookies.clear()
    calls = []
    monkeypatch.setattr(auth, "account_active", lambda u: calls.append(u) or True)

    client.get("/api/auth/me", headers=headers)
    assert calls == []
    _age_ad_check(25)
    client.get("/api/auth/me", headers=headers)
    client.get("/api/auth/me", headers=headers)
    assert calls == ["alice"]


def test_last_used_at_is_maintained(client):
    login(client)
    token = make_token(client)["token"]
    assert client.get("/api/me/tokens").json()[0]["last_used_at"] is None
    client.get("/api/auth/me", headers=bearer(token))
    assert client.get("/api/me/tokens").json()[0]["last_used_at"] is not None


# --- settings, directory, errors --------------------------------------------------------


def test_me_settings_get_and_patch(client):
    login(client)
    assert client.get("/api/me/settings").json() == {"email_summary": False}
    assert client.patch("/api/me/settings", json={"email_summary": True}).json() == {
        "email_summary": True
    }
    assert client.get("/api/me/settings").json() == {"email_summary": True}


def test_directory_search_needs_login_and_min_length(client):
    assert client.get("/api/directory/search?q=al").status_code == 401
    login(client)
    assert client.get("/api/directory/search?q=al").json() == [
        {"username": "alice", "name": "Alice", "email": None}
    ]
    r = client.get("/api/directory/search?q=a")
    assert r.status_code == 422 and err_code(r) == "validation_error"


def test_unknown_api_path_uses_uniform_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and err_code(r) == "not_found"


# --- ownership --------------------------------------------------------------------------


def test_owned_meeting_is_404_for_foreign_and_unknown(client):
    @client.app.get("/api/_test/meetings/{meeting_id}")
    def _probe(meeting: OwnedMeeting):
        return {"id": meeting.id}

    login(client, "alice")
    with Session(get_engine()) as s:
        alice = s.exec(select(User).where(User.username == "alice")).one()
        mine = Meeting(
            owner_id=alice.id, title="m", source=MeetingSource.upload, status=MeetingStatus.done
        )
        s.add(mine)
        s.commit()
        mine_id = mine.id
    assert client.get(f"/api/_test/meetings/{mine_id}").json() == {"id": mine_id}

    client.cookies.clear()
    login(client, "bob")
    foreign = client.get(f"/api/_test/meetings/{mine_id}")
    unknown = client.get("/api/_test/meetings/does-not-exist")
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()  # no existence leak


# --- LDAP against ldap3's MOCK_SYNC -----------------------------------------------------

BASE = "OU=Employees,DC=test"
SVC_DN = "CN=svc,OU=Service,DC=test"
JANE_DN = f"CN=Jane Doe,{BASE}"
OFF_DN = f"CN=Off Boarded,{BASE}"


@pytest.fixture
def ldap(monkeypatch):
    server = Server("mock")
    conn = Connection(server, client_strategy=MOCK_SYNC)
    person = {"objectClass": ["top", "user", "person"], "objectCategory": "person"}
    conn.strategy.add_entry(SVC_DN, {"userPassword": "svc-pw", "objectClass": "user"})
    conn.strategy.add_entry(
        JANE_DN,
        {**person, "sAMAccountName": "jdoe", "userPassword": "s3cret", "displayName": "Jane Doe",
         "mail": "jane@example.com", "userAccountControl": 512},
    )  # fmt: skip
    conn.strategy.add_entry(
        OFF_DN,
        {**person, "sAMAccountName": "off", "userPassword": "pw", "displayName": "Off Boarded",
         "userAccountControl": 514},
    )  # fmt: skip
    s = get_settings()
    for name, value in {
        "auth_mode": "ldap", "ldap_app_dn": SVC_DN, "ldap_app_password": "svc-pw",
        "ldap_search_base": BASE, "ldap_required_group": None,
    }.items():  # fmt: skip
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(auth, "_server", lambda: server)
    monkeypatch.setattr(auth, "_LDAP_STRATEGY", MOCK_SYNC)


def test_ldap_login_ok_upserts_user_with_directory_attributes(client, ldap):
    client.base_url = "https://localhost"  # outside dev mode the cookie is always Secure
    r = login(client, "JDoe", "s3cret")
    assert r.status_code == 200, r.text
    assert r.json() == {"username": "jdoe", "display_name": "Jane Doe", "email": "jane@example.com"}
    assert "secure" in r.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").json()["email"] == "jane@example.com"


def test_ldap_wrong_password_unknown_user_and_disabled_account_are_401(client, ldap):
    assert err_code(login(client, "jdoe", "wrong")) == "invalid_credentials"
    assert err_code(login(client, "nobody", "x")) == "invalid_credentials"
    assert err_code(login(client, "off", "pw")) == "invalid_credentials"


def test_ldap_empty_password_is_not_an_anonymous_bind(ldap):
    with pytest.raises(auth.ApiError) as exc:
        auth.authenticate("jdoe", "")
    assert exc.value.code == "invalid_credentials"


def test_ldap_injection_attempt_matches_nothing(client, ldap):
    assert err_code(login(client, "*", "x")) == "invalid_credentials"
    assert err_code(login(client, "j*", "s3cret")) == "invalid_credentials"
    assert err_code(login(client, "x)(sAMAccountName=jdoe", "s3cret")) == "invalid_credentials"


def test_ldap_filters_are_escaped(monkeypatch):
    monkeypatch.setattr(get_settings(), "ldap_required_group", "CN=G(1),DC=x")
    f = auth.user_filter("a)(uid=*")
    assert "a\\29\\28uid=\\2a" in f
    assert "CN=G\\281\\29,DC=x" in f  # group DN escaped too
    assert "\\2a" in auth.directory_filter("*")


def test_ldap_account_active_and_directory_search(ldap):
    assert auth.account_active("jdoe") is True
    assert auth.account_active("off") is False
    assert auth.account_active("ghost") is False
    assert [(e.username, e.name, e.email) for e in auth.search_directory("doe")] == [
        ("jdoe", "Jane Doe", "jane@example.com")
    ]
    assert auth.search_directory("boarded") == []  # disabled accounts are hidden


def test_ldap_unreachable_is_503(client, ldap, monkeypatch):
    monkeypatch.setattr(get_settings(), "ldap_app_password", "wrong-service-pw")
    r = login(client, "jdoe", "s3cret")
    assert r.status_code == 503 and err_code(r) == "directory_unavailable"


def test_ldap_find_identity_without_password(ldap):
    assert auth.find_identity(" JDoe ") == auth.Identity("jdoe", "Jane Doe", "jane@example.com")
    assert auth.find_identity("off") is None  # disabled
    assert auth.find_identity("ghost") is None
