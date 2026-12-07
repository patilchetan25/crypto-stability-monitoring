from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from src.api.main import app, get_repo
from src.domain.models import utcnow
from src.por.merkle import proof_for
from src.worker import run_once
from tests.conftest import FakePriceSource, FakeSupplySource

STABLE = {"tether": 1.0002, "usd-coin": 0.9999, "dai": 1.0001}


@pytest.fixture
def client(repo):
    app.dependency_overrides[get_repo] = lambda: repo
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def filled(repo):
    run_once(repo, [FakePriceSource("coingecko", STABLE, 5e9, 1e11)], FakeSupplySource({"tether": 1.7e11}), now=utcnow())
    return repo


def test_health_reports_stale_when_empty(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["stale"] is True


def test_unknown_coin_404(client):
    assert client.get("/v1/coins/doge/latest").status_code == 404


def test_latest_is_503_when_no_data(client):
    r = client.get("/v1/coins/tether/latest")
    assert r.status_code == 503
    assert "stale_since" in r.json()


def test_latest_and_history(client, filled):
    r = client.get("/v1/coins/tether/latest")
    assert r.status_code == 200
    body = r.json()
    assert body["symbol"] == "USDT"
    assert body["score"]["level"] == "LOW"
    assert body["coverage"]["is_mock"] is True
    hist = client.get("/v1/coins/tether/history?range=24h").json()
    assert len(hist) == 1


def test_por_latest_and_verify(client, filled):
    por = client.get("/v1/por/tether/latest").json()
    record = por["records"][3]
    proof = proof_for(por["records"], 3)
    ok = client.post("/v1/por/verify", json={"record": record, "proof": proof, "root": por["merkle_root"]}).json()
    assert ok == {"verified": True}
    bad = client.post("/v1/por/verify", json={"record": {**record, "amount_usd": 1}, "proof": proof, "root": por["merkle_root"]})
    assert bad.json() == {"verified": False}


def test_verify_rejects_malformed_root(client):
    r = client.post("/v1/por/verify", json={"record": {}, "proof": [], "root": "0xzz"})
    assert r.status_code == 422


def test_alerts_endpoint(client, filled):
    since = (utcnow() - timedelta(days=1)).isoformat()
    assert client.get("/v1/alerts", params={"since": since}).status_code == 200
