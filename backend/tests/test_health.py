import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, format_config_error
from app.main import create_app


def test_health_returns_ok():
    client = TestClient(create_app())
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_spa_fallback_serves_index_but_not_for_api(tmp_path):
    (tmp_path / "index.html").write_text("<html>spa</html>")
    (tmp_path / "app.js").write_text("console.log(1)")
    client = TestClient(create_app(static_dir=tmp_path))
    assert "spa" in client.get("/some/route").text
    assert client.get("/app.js").text == "console.log(1)"
    assert client.get("/api/unknown").status_code == 404


def test_hashed_assets_are_immutable_everything_else_revalidates(tmp_path):
    (tmp_path / "index.html").write_text("<html>spa</html>")
    (tmp_path / "sw.js").write_text("")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("")
    client = TestClient(create_app(static_dir=tmp_path))
    assert "immutable" in client.get("/assets/index-abc123.js").headers["cache-control"]
    assert client.get("/sw.js").headers["cache-control"] == "no-cache"
    assert client.get("/settings").headers["cache-control"] == "no-cache"


def test_spa_fallback_does_not_leak_files_outside_static_dir(tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>spa</html>")
    (tmp_path / "secret.txt").write_text("top secret")
    client = TestClient(create_app(static_dir=static))
    assert "top secret" not in client.get("/%2e%2e/secret.txt").text


def test_missing_session_secret_gives_clear_message(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "SESSION_SECRET" in format_config_error(exc.value)


def test_ldap_mode_requires_service_password(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "ldap")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "LDAP_APP_PASSWORD" in format_config_error(exc.value)


def test_unknown_timezone_is_a_startup_error(monkeypatch):
    monkeypatch.setenv("TIMEZONE", "Mars/Olympus")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "TIMEZONE" in format_config_error(exc.value)
