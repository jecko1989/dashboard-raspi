"""Sicurezza API: enforcement admin sugli endpoint mutanti, rate limit del login, TOFU SSH.

Nuovo file: test_security.py copre solo hash e JWT, niente su route e SSH.
"""
from __future__ import annotations

import paramiko
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401 - registra i modelli su Base.metadata
from app.api.routes import auth as auth_routes
from app.api.routes import commands as commands_routes
from app.api.routes import shell as shell_routes
from app.core.config import get_settings
from app.core.ratelimit import RateLimiter
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User
from app.ssh.client import _PersistentTofuPolicy


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as s:
        s.add(User(username="boss", hashed_password=hash_password("pw-boss-123"), is_admin=True, is_active=True))
        s.add(User(username="mortal", hashed_password=hash_password("pw-mortal-123"), is_admin=False, is_active=True))
        s.commit()

    def _db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    try:
        yield TestClient(app)  # senza `with`: niente lifespan, niente scheduler/SSH
    finally:
        app.dependency_overrides.clear()


def _auth(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(username)}"}


MUTATIONS = [
    ("post", "/api/devices", {}),
    ("put", "/api/devices/x", {}),
    ("delete", "/api/devices/x", None),
    ("post", "/api/luoghi", {}),
    ("put", "/api/luoghi/x", {}),
    ("delete", "/api/luoghi/x", None),
    ("post", "/api/devices/x/commands/reboot", {"confirm": True}),
    ("post", "/api/devices/x/commands/shutdown", {"confirm": True}),
    ("post", "/api/devices/x/commands/update", {"confirm": True}),
    ("post", "/api/devices/x/services/ssh/start", {"confirm": True}),
    ("post", "/api/devices/x/services/ssh/stop", {"confirm": True}),
    ("post", "/api/devices/x/services/ssh/restart", {"confirm": True}),
    ("post", "/api/devices/x/commands/tailscale", {"confirm": True, "exit_node": True}),
    ("post", "/api/devices/x/commands/myst", {"confirm": True, "action": "stop"}),
    ("post", "/api/devices/x/commands/fan", {"confirm": True, "mode": "pwm"}),
    ("put", "/api/settings/history", {"enabled": True}),
    ("get", "/api/settings/notifications", None),
    ("put", "/api/settings/notifications", {"chat_id": "42"}),
]


@pytest.mark.parametrize(("method", "url", "body"), MUTATIONS)
def test_mutations_require_admin(client, monkeypatch, method, url, body):
    monkeypatch.setattr(commands_routes, "_limiter", RateLimiter(limit=10, window_seconds=60))
    kw = {"json": body} if body is not None else {}
    assert getattr(client, method)(url, headers=_auth("mortal"), **kw).status_code == 403
    assert getattr(client, method)(url, **kw).status_code == 401
    # l'admin supera il controllo (poi puo' fallire per validazione/404, ma non 401/403)
    assert getattr(client, method)(url, headers=_auth("boss"), **kw).status_code not in (401, 403)


def test_history_is_off_until_an_admin_enables_it(client):
    url = "/api/settings/history"
    assert client.get(url, headers=_auth("mortal")).json() == {"enabled": False}
    client.put(url, headers=_auth("boss"), json={"enabled": True})
    assert client.get(url, headers=_auth("mortal")).json() == {"enabled": True}


def test_telegram_settings_never_return_the_token(client):
    url, boss = "/api/settings/notifications", _auth("boss")
    token = "123456:" + "A" * 35
    saved = client.put(url, headers=boss, json={"bot_token": f" {token} ", "chat_id": "-10042"})
    assert saved.json() == {"token_set": True, "chat_id": "-10042"}
    assert token not in client.get(url, headers=boss).text
    for bad in ({"bot_token": "123:x/../y", "chat_id": "1"}, {"chat_id": "non valido"}):
        assert client.put(url, headers=boss, json=bad).status_code == 422
    client.put(url, headers=boss, json={"bot_token": "", "chat_id": ""})
    assert client.get(url, headers=boss).json() == {"token_set": False, "chat_id": ""}


def test_telegram_token_is_never_stored_without_a_key(client, monkeypatch):
    url, boss = "/api/settings/notifications", _auth("boss")
    for key in ("", "non-valida"):
        monkeypatch.setattr(get_settings(), "settings_encryption_key", key)
        response = client.put(
            url, headers=boss, json={"bot_token": "123456:" + "A" * 35, "chat_id": "42"}
        )
        assert response.status_code == 409 and "SETTINGS_ENCRYPTION_KEY" in response.json()["detail"]
        assert client.get(url, headers=boss).json() == {"token_set": False, "chat_id": ""}


def test_login_ok_and_wrong_password(client):
    ok = client.post("/api/auth/login", json={"username": "boss", "password": "pw-boss-123"})
    assert ok.status_code == 200 and ok.json()["access_token"]
    assert client.post("/api/auth/login", json={"username": "boss", "password": "no"}).status_code == 401


def test_login_rate_limited(client, monkeypatch):
    monkeypatch.setattr(auth_routes, "_login_limiter", RateLimiter(limit=2, window_seconds=60))
    bad = {"username": "boss", "password": "no"}
    assert [client.post("/api/auth/login", json=bad).status_code for _ in range(3)] == [401, 401, 429]


def test_tofu_saves_first_key_then_rejects_a_different_one(tmp_path):
    path = str(tmp_path / "known_hosts")
    key1, key2 = paramiko.RSAKey.generate(1024), paramiko.RSAKey.generate(1024)

    _PersistentTofuPolicy(path).missing_host_key(paramiko.SSHClient(), "pi1", key1)

    again = paramiko.SSHClient()
    again.load_host_keys(path)
    assert again._host_keys.check("pi1", key1)  # stessa chiave: ok
    assert not again._host_keys.check("pi1", key2)  # chiave diversa: verrebbe rifiutata

    # un secondo host non cancella il primo
    _PersistentTofuPolicy(path).missing_host_key(paramiko.SSHClient(), "pi2", key2)
    final = paramiko.SSHClient()
    final.load_host_keys(path)
    assert final._host_keys.check("pi1", key1) and final._host_keys.check("pi2", key2)


def test_shell_token_travels_as_subprotocol_not_in_url(client, monkeypatch):
    """Il JWT nell'URL finirebbe nei log: la query string non e' piu' accettata."""
    monkeypatch.setattr(shell_routes, "SessionLocal", lambda: next(app.dependency_overrides[get_db]()))
    token = create_access_token("boss")

    def close_reason(url: str, **kwargs) -> str:
        with client.websocket_connect(url, **kwargs) as ws:
            return ws.receive()["reason"]

    url = "/api/ws/devices/inesistente/shell"
    # superata l'autenticazione, l'errore riguarda il device
    assert close_reason(url, subprotocols=["bearer", token]) == "Device non trovato"
    assert close_reason(f"{url}?token={token}") == "Token mancante"


def test_notification_test_is_admin_only(client):
    url = "/api/settings/notifications/test"
    assert client.post(url, headers=_auth("mortal")).status_code == 403
    assert client.post(url, headers=_auth("boss")).status_code == 502  # non configurate
