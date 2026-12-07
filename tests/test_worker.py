from datetime import timedelta

from src.worker import run_once
from tests.conftest import NOW, FailingSource, FakePriceSource, FakeSupplySource

STABLE = {"tether": 1.0002, "usd-coin": 0.9999, "dai": 1.0001}
SUPPLY = FakeSupplySource({"tether": 1.7e11, "usd-coin": 6.8e10, "dai": 3.6e9})


def test_cycle_scores_every_coin_and_simulates_reserves(repo):
    out = run_once(repo, [FakePriceSource("coingecko", STABLE, 5e9, 1e11), FakePriceSource("defillama", STABLE)], SUPPLY, now=NOW)
    assert {s.coin for s in out.scores} == set(STABLE)
    assert all(s.level == "LOW" for s in out.scores)
    reserves = repo.latest_reserves()
    assert len(reserves) == 3 and reserves["is_mock"].all()
    # simulated coverage must never feed the score
    assert all("coverage" not in s.factors for s in out.scores)


def test_failing_source_is_isolated_and_recorded(repo):
    out = run_once(repo, [FakePriceSource("coingecko", STABLE), FailingSource()], SUPPLY, now=NOW)
    assert len(out.scores) == 3
    runs = {r.source: r for r in out.runs}
    assert runs["coingecko"].ok and not runs["broken"].ok
    assert "boom" in runs["broken"].error


def test_level_change_raises_alert(repo):
    run_once(repo, [FakePriceSource("coingecko", STABLE)], SUPPLY, now=NOW)
    depeg = {**STABLE, "usd-coin": 0.88}
    out = run_once(repo, [FakePriceSource("coingecko", depeg)], SUPPLY, now=NOW + timedelta(minutes=5))
    usdc = [a for a in out.alerts if a.coin == "usd-coin" and a.kind == "level_change"]
    assert usdc and usdc[0].severity == "critical"
    assert len(repo.alerts()) >= 1


def test_source_divergence_alert_is_deduplicated(repo):
    a = FakePriceSource("coingecko", STABLE)
    b = FakePriceSource("defillama", {**STABLE, "dai": 1.006})
    first = run_once(repo, [a, b], SUPPLY, now=NOW)
    second = run_once(repo, [a, b], SUPPLY, now=NOW + timedelta(minutes=5))
    assert [x.kind for x in first.alerts if x.coin == "dai"].count("source_divergence") == 1
    assert [x.kind for x in second.alerts if x.coin == "dai"].count("source_divergence") == 0


def test_real_attestation_feeds_coverage(repo, tmp_path, monkeypatch):
    path = tmp_path / "att.csv"
    path.write_text(
        "coin,attested_at,total_reserves,total_liabilities,composition_json,source_url\ntether,2025-12-31,97,100,,https://example.com\n"
    )
    monkeypatch.setattr("src.settings.ATTESTATIONS_PATH", path)
    out = run_once(repo, [FakePriceSource("coingecko", STABLE)], SUPPLY, now=NOW)
    usdt = next(s for s in out.scores if s.coin == "tether")
    assert "coverage" in usdt.factors
    assert usdt.level == "HIGH"  # coverage 0.97 < 1.0 is critical
