"""Authentication: LDAP/AD or dev users, login throttle, session JWT, API-token helpers.

All functions here are blocking (ldap3, DB); call them from sync routes/dependencies, which
FastAPI runs in its threadpool. Passwords and tokens are never logged.
"""

import hashlib
import hmac
import logging
import secrets
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import jwt
from ldap3 import NONE, SYNC, Connection, Server, Tls
from ldap3.core.exceptions import LDAPBindError, LDAPException, LDAPInvalidCredentialsResult
from ldap3.utils.conv import escape_filter_chars
from sqlmodel import Session, select

from app.config import get_settings
from app.errors import ApiError
from app.models import User, utcnow

log = logging.getLogger(__name__)

SESSION_COOKIE = "murmur_session"
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "murmur"
TOKEN_PREFIX = "mur_"  # noqa: S105 (not a secret)
TOKEN_DISPLAY_PREFIX_LEN = 8
AD_RECHECK_INTERVAL = timedelta(hours=24)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 300
LDAPS_PORT = 636
LDAP_TIMEOUT_S = 10
DIRECTORY_MAX_RESULTS = 10
DIRECTORY_FETCH_LIMIT = 50  # fetched before dropping disabled accounts
UAC_ACCOUNTDISABLE = 0x2
MATCHING_RULE_IN_CHAIN = "1.2.840.113556.1.4.1941"

_LDAP_STRATEGY = SYNC  # tests swap in MOCK_SYNC


@dataclass(frozen=True)
class Identity:
    username: str  # lowercase
    display_name: str
    email: str | None


@dataclass(frozen=True)
class DirectoryEntry:
    username: str  # lowercase
    name: str
    email: str | None


def _directory_unavailable() -> ApiError:
    return ApiError("directory_unavailable", "Der Anmeldedienst ist nicht erreichbar.", 503)


def invalid_credentials() -> ApiError:
    return ApiError("invalid_credentials", "Benutzername oder Passwort ist falsch.", 401)


# --- Dev mode ---------------------------------------------------------------------------


def _dev_users() -> dict[str, str]:
    pairs = (p.split(":", 1) for p in (get_settings().dev_users or "").split(",") if ":" in p)
    return {name.strip().lower(): pw for name, pw in pairs}


def _authenticate_dev(username: str, password: str) -> Identity:
    expected = _dev_users().get(username)
    if expected is None or not hmac.compare_digest(expected.encode(), password.encode()):
        raise invalid_credentials()
    return Identity(username, username.title(), None)


# --- LDAP -------------------------------------------------------------------------------


def _server() -> Server:
    s = get_settings()
    use_ssl = s.ldap_use_tls and s.ldap_server_port == LDAPS_PORT
    return Server(
        s.ldap_server_host,
        port=s.ldap_server_port,
        use_ssl=use_ssl,
        get_info=NONE,
        connect_timeout=LDAP_TIMEOUT_S,
        tls=Tls(validate=ssl.CERT_REQUIRED) if s.ldap_use_tls else None,  # verify the AD cert
    )


def _connect(user_dn: str, password: str) -> Connection:
    """Bound connection; raises LDAPException (bind failure included)."""
    s = get_settings()
    starttls = s.ldap_use_tls and s.ldap_server_port != LDAPS_PORT
    conn = Connection(
        _server(),
        user=user_dn,
        password=password,
        client_strategy=_LDAP_STRATEGY,
        receive_timeout=LDAP_TIMEOUT_S,
        raise_exceptions=False,
    )
    if starttls:
        conn.open(read_server_info=False)
        if not conn.start_tls(read_server_info=False):
            raise LDAPBindError("StartTLS failed")
    if not conn.bind():
        raise LDAPBindError("bind failed")
    return conn


def _service_connection() -> Connection:
    s = get_settings()
    try:
        return _connect(s.ldap_app_dn, s.ldap_app_password or "")
    except LDAPException:
        log.exception("LDAP service bind failed")
        raise _directory_unavailable() from None


def _first(attrs: dict[str, Any], name: str) -> str | None:
    value = attrs.get(name)
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value) if value not in (None, "") else None


def _group_filter() -> str:
    group = get_settings().ldap_required_group
    if not group:
        return ""
    return f"(memberOf:{MATCHING_RULE_IN_CHAIN}:={escape_filter_chars(group)})"


def user_filter(username: str) -> str:
    """Filter for one account by name; the name is always escaped, the group clause optional."""
    attr = get_settings().ldap_attribute_for_username
    return f"(&(objectClass=user)({attr}={escape_filter_chars(username)}){_group_filter()})"


def directory_filter(query: str) -> str:
    s = get_settings()
    q = escape_filter_chars(query)
    return (
        "(&(objectClass=user)(objectCategory=person)"
        f"(|({s.ldap_attribute_for_display_name}=*{q}*)"
        f"({s.ldap_attribute_for_username}=*{q}*)({s.ldap_attribute_for_mail}=*{q}*)))"
    )


def _search(conn: Connection, ldap_filter: str, attrs: list[str], limit: int) -> list[dict]:
    conn.search(get_settings().ldap_search_base, ldap_filter, attributes=attrs, size_limit=limit)
    if (conn.result or {}).get("description") not in ("success", "sizeLimitExceeded"):
        log.error("LDAP search failed: %s", (conn.result or {}).get("description"))
        raise _directory_unavailable()
    return [r for r in conn.response or [] if r.get("type") == "searchResEntry"]


def _is_enabled(attributes: dict[str, Any]) -> bool:
    uac = _first(attributes, "userAccountControl")
    return not (uac and uac.isdigit() and int(uac) & UAC_ACCOUNTDISABLE)


def _authenticate_ldap(username: str, password: str) -> Identity:
    if not password:  # an empty password would be an anonymous (successful) bind
        raise invalid_credentials()
    attrs = _identity_attrs()
    try:
        with _service_connection() as svc:
            found = _search(svc, user_filter(username), attrs, 1)
        if not found or not _is_enabled(found[0]["attributes"]):
            raise invalid_credentials()
        try:
            _connect(found[0]["dn"], password).unbind()
        except (LDAPBindError, LDAPInvalidCredentialsResult):
            raise invalid_credentials() from None
    except LDAPException:
        log.exception("LDAP login failed technically")
        raise _directory_unavailable() from None
    return _identity(found[0]["attributes"], username)


def _identity_attrs() -> list[str]:
    s = get_settings()
    return [
        s.ldap_attribute_for_username,
        s.ldap_attribute_for_mail,
        s.ldap_attribute_for_display_name,
        "userAccountControl",
    ]


def _identity(attrs: dict[str, Any], username: str) -> Identity:
    s = get_settings()
    canonical = (_first(attrs, s.ldap_attribute_for_username) or username).lower()
    return Identity(
        canonical,
        _first(attrs, s.ldap_attribute_for_display_name) or canonical,
        _first(attrs, s.ldap_attribute_for_mail),
    )


def authenticate(username: str, password: str) -> Identity:
    """Verify credentials; raises ApiError (401 / 503). Username is normalised to lowercase."""
    username = username.strip().lower()
    if get_settings().auth_mode == "dev":
        return _authenticate_dev(username, password)
    return _authenticate_ldap(username, password)


def account_active(username: str) -> bool:
    """Does the AD account still exist, is it enabled and in the required group?"""
    if get_settings().auth_mode == "dev":
        return username in _dev_users()
    try:
        with _service_connection() as svc:
            found = _search(svc, user_filter(username), ["userAccountControl"], 1)
    except LDAPException:
        log.exception("LDAP account check failed")
        raise _directory_unavailable() from None
    return bool(found) and _is_enabled(found[0]["attributes"])


def find_identity(username: str) -> Identity | None:
    """Look up an active account by username without its password (e.g. to share with it)."""
    username = username.strip().lower()
    s = get_settings()
    if s.auth_mode == "dev":
        return Identity(username, username.title(), None) if username in _dev_users() else None
    attrs = _identity_attrs()
    try:
        with _service_connection() as svc:
            found = _search(svc, user_filter(username), attrs, 1)
    except LDAPException:
        log.exception("LDAP user lookup failed")
        raise _directory_unavailable() from None
    if not found or not _is_enabled(found[0]["attributes"]):
        return None
    return _identity(found[0]["attributes"], username)


def search_directory(query: str) -> list[DirectoryEntry]:
    s = get_settings()
    if s.auth_mode == "dev":
        q = query.lower()
        return [DirectoryEntry(n, n.title(), None) for n in _dev_users() if q in n][
            :DIRECTORY_MAX_RESULTS
        ]
    attrs = [
        s.ldap_attribute_for_username,
        s.ldap_attribute_for_display_name,
        s.ldap_attribute_for_mail,
        "userAccountControl",
    ]
    try:
        with _service_connection() as svc:
            found = _search(svc, directory_filter(query), attrs, DIRECTORY_FETCH_LIMIT)
    except LDAPException:
        log.exception("LDAP directory search failed")
        raise _directory_unavailable() from None
    entries = [
        DirectoryEntry(
            (_first(r["attributes"], s.ldap_attribute_for_username) or "").lower(),
            _first(r["attributes"], s.ldap_attribute_for_display_name) or "",
            _first(r["attributes"], s.ldap_attribute_for_mail),
        )
        for r in found
        if _is_enabled(r["attributes"])
    ]
    return [e for e in entries if e.name and e.username][:DIRECTORY_MAX_RESULTS]


# --- Login throttle ---------------------------------------------------------------------


class LoginThrottle:
    """5 failures per username -> locked for 5 minutes.

    ponytail: in-memory, single process; move to the DB if we ever run several workers.
    """

    def __init__(self) -> None:
        # name -> (failures, locked_until, last_failure)
        self._state: dict[str, tuple[int, float, float]] = {}
        self._lock = threading.Lock()  # sync routes run in a threadpool

    def check(self, name: str) -> None:
        with self._lock:
            _, locked_until, _ = self._state.get(name, (0, 0.0, 0.0))
        if locked_until > time.monotonic():
            raise ApiError(
                "too_many_attempts",
                "Zu viele Fehlversuche. Bitte in einigen Minuten erneut versuchen.",
                429,
            )

    def failure(self, name: str) -> None:
        now = time.monotonic()
        with self._lock:
            # drop stale entries so attacker-chosen usernames cannot grow the dict forever
            self._state = {k: v for k, v in self._state.items() if now - v[2] < LOGIN_LOCK_SECONDS}
            count, locked_until, _ = self._state.get(name, (0, 0.0, 0.0))
            if locked_until and locked_until <= now:  # a previous lock has expired
                count = 0
            count += 1
            locked_until = now + LOGIN_LOCK_SECONDS if count >= LOGIN_MAX_FAILURES else 0.0
            self._state[name] = (count, locked_until, now)

    def success(self, name: str) -> None:
        with self._lock:
            self._state.pop(name, None)


login_throttle = LoginThrottle()


# --- Session JWT ------------------------------------------------------------------------


def create_session_token(username: str) -> str:
    now = utcnow()
    claims = {
        "sub": username,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(hours=get_settings().session_max_age_hours),
    }
    return jwt.encode(claims, get_settings().session_secret, algorithm=JWT_ALGORITHM)


def decode_session_token(token: str) -> str:
    """Username from a valid session JWT; raises ApiError 401 otherwise."""
    try:
        claims = jwt.decode(
            token,
            get_settings().session_secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "sub", "iss"]},
        )
    except jwt.PyJWTError:
        raise ApiError("session_invalid", "Bitte erneut anmelden.", 401) from None
    return str(claims["sub"])


# --- API tokens -------------------------------------------------------------------------


def new_api_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_api_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- Users ------------------------------------------------------------------------------


def upsert_user(session: Session, identity: Identity, *, login: bool = True) -> User:
    """Create or refresh the user row; `login=False` when a meeting is shared with them."""
    now = utcnow()
    user = session.exec(select(User).where(User.username == identity.username)).first()
    if user is None:
        user = User(username=identity.username, display_name=identity.display_name)
    user.display_name = identity.display_name
    user.email = identity.email
    if login:
        user.last_login_at = now
    user.ad_checked_at = now
    session.add(user)
    session.commit()
    session.refresh(user)
    return user
