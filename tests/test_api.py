import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest
from fastapi.testclient import TestClient

from app import nbu, security
from app.db import db, init_db
from app.main import app

FAKE = [
    {"r030": 840, "txt": "Долар США", "rate": 40.0, "cc": "USD", "exchangedate": "07.12.2026"},
    {"r030": 978, "txt": "Євро", "rate": 50.0, "cc": "EUR", "exchangedate": "07.12.2026"},
]
client = TestClient(app)
init_db()
KEY = "test-key-1"
KEY2 = "test-key-2"
with db() as c:
    for n, k in (("tester", KEY), ("other", KEY2)):
        c.execute("INSERT OR IGNORE INTO api_keys (name, key_hash, created_at) VALUES (?,?,?)",
                  (n, security.hash_key(k), "now"))
H = {"X-API-Key": KEY}


@pytest.fixture(autouse=True)
def fake_nbu(monkeypatch):
    nbu._cache.clear()
    monkeypatch.setattr(nbu, "_get", lambda url, ttl=nbu.TTL: (FAKE, False))
    security._hits.clear()


def test_service_endpoints_are_public():
    assert client.get("/health").status_code == 200
    v = client.get("/version").json()
    assert v["version"] and "git_commit" in v
    eps = client.get("/endpoints").json()["endpoints"]
    assert sum(1 for e in eps if e["auth"]) >= 10


def test_no_key_or_wrong_key_gives_401():
    assert client.get("/rates").status_code == 401
    assert client.get("/rates", headers={"X-API-Key": "bad"}).status_code == 401


def test_rates_and_convert():
    r = client.get("/rates/usd", headers=H).json()
    assert r["rate"] == 40.0
    c = client.get("/convert?from=USD&to=EUR&amount=100", headers=H).json()
    assert c["result"] == 80.0
    assert client.get("/rates/xxx", headers=H).status_code == 404


def test_watchlist_crud_and_status():
    body = {"code": "usd", "target": 39, "direction": "above", "note": "тест"}
    created = client.post("/watchlist", json=body, headers=H)
    assert created.status_code == 201
    i = created.json()["id"]
    assert client.get(f"/watchlist/{i}/status", headers=H).json()["reached"] is True
    body["target"] = 45
    assert client.put(f"/watchlist/{i}", json=body, headers=H).json()["target"] == 45
    assert client.get(f"/watchlist/{i}/status", headers=H).json()["reached"] is False
    # чужий ключ не бачить цей запис
    assert client.get(f"/watchlist/{i}", headers={"X-API-Key": KEY2}).status_code == 404
    assert client.delete(f"/watchlist/{i}", headers=H).status_code == 200
    assert client.get(f"/watchlist/{i}", headers=H).status_code == 404


def test_validation_error():
    r = client.post("/watchlist", json={"code": "US", "target": -1}, headers=H)
    assert r.status_code == 422


def test_rate_limit_429(monkeypatch):
    monkeypatch.setattr(security, "RATE_LIMIT", 3)
    codes = [client.get("/rates", headers=H).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    assert client.get("/rates", headers=H).headers["retry-after"]


def test_external_down_returns_503(monkeypatch):
    def boom(url, ttl=nbu.TTL):
        raise nbu.ExternalUnavailable()
    monkeypatch.setattr(nbu, "_get", boom)
    assert client.get("/rates", headers=H).status_code == 503


def test_stale_cache_used_when_nbu_fails(monkeypatch):
    import httpx
    monkeypatch.undo()
    nbu._cache.clear()
    nbu._cache[nbu.CURRENT_URL] = (0, FAKE)   # дуже старий кеш
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("x")))
    r = client.get("/rates", headers=H).json()
    assert r["stale"] is True and r["count"] == 2


def test_requests_are_logged():
    client.get("/rates", headers=H)
    with db() as c:
        row = c.execute("SELECT * FROM request_log WHERE key_name='tester' ORDER BY id DESC LIMIT 1").fetchone()
    assert row["path"] == "/rates" and row["status"] == 200


def test_cors_preflight():
    r = client.options("/rates", headers={
        "Origin": "https://petro-solomchak.politechlinux.webuniverseua.com",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-api-key"})
    assert r.status_code == 200
    assert "x-api-key" in r.headers["access-control-allow-headers"].lower()
