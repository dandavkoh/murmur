"""The OpenAPI document is the contract for the frontend and external clients: keep it complete."""

import pytest

METHODS = {"get", "put", "post", "patch", "delete"}
PUBLIC = {"/api/auth/login", "/api/auth/logout", "/api/config", "/api/health"}
# bodies that are not JSON models: audio / PDF / SSE streams
STREAMS = {"/api/meetings/{meeting_id}/events", "/api/meetings/{meeting_id}/audio",
           "/api/meetings/{meeting_id}/summary.pdf"}  # fmt: skip


@pytest.fixture
def spec(client):
    return client.get("/openapi.json").json()


def _operations(spec):
    for path, item in spec["paths"].items():
        for method, op in item.items():
            if method in METHODS:
                yield path, method, op


def test_security_schemes_are_declared(spec):
    schemes = spec["components"]["securitySchemes"]
    assert schemes["BearerAuth"]["scheme"] == "bearer"
    assert schemes["CookieAuth"]["in"] == "cookie"


def test_every_operation_is_documented(spec):
    problems = []
    for path, method, op in _operations(spec):
        where = f"{method.upper()} {path}"
        if not op.get("summary"):
            problems.append(f"{where}: no summary")
        if not op.get("tags"):
            problems.append(f"{where}: no tags")
        if path not in PUBLIC and not op.get("security"):
            problems.append(f"{where}: no security")
        if path not in PUBLIC and "401" not in op["responses"]:
            problems.append(f"{where}: 401 undocumented")
        ok = [c for c in op["responses"] if c.startswith("2")]
        if not ok:
            problems.append(f"{where}: no 2xx response")
        elif path not in STREAMS and ok[0] != "204" and "content" not in op["responses"][ok[0]]:
            problems.append(f"{where}: {ok[0]} has no response model")
        if path.startswith("/api/meetings/{") and "404" not in op["responses"]:
            problems.append(f"{where}: 404 undocumented")
    assert not problems, "\n".join(problems)


def test_tags_have_descriptions(spec):
    described = {t["name"] for t in spec.get("tags", []) if t.get("description")}
    used = {t for _, _, op in _operations(spec) for t in op["tags"]}
    assert used <= described, used - described


def test_oversized_json_body_is_rejected(client):
    r = client.post("/api/auth/login", content=b"x" * (1024 * 1024 + 1))
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "body_too_large"


def test_only_chunk_puts_skip_the_body_limit(client):
    big = b"x" * (1024 * 1024 + 1)
    r = client.put("/api/meetings/00000000-0000-0000-0000-000000000000/speakers", content=big)
    assert r.status_code == 413


def test_body_without_content_length_is_rejected(client):
    r = client.post("/api/auth/login", content=iter([b"{}"]))  # streamed: chunked encoding
    assert r.status_code == 413
