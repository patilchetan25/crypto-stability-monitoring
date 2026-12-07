from datetime import timedelta

from src.domain.models import Alert, MarketTick, RiskScore
from src.storage.repo import normalize_url
from tests.conftest import NOW


def _tick(price=1.0, minutes=0, source="coingecko", coin="tether"):
    return MarketTick(coin=coin, source=source, price=price, event_time=NOW + timedelta(minutes=minutes))


def _score(coin, score, minutes=0, level="LOW"):
    return RiskScore(
        coin=coin,
        score=score,
        level=level,
        confidence="HIGH",
        factors={"peg": score},
        reasons=["r"],
        scorer_version="v1",
        computed_at=NOW + timedelta(minutes=minutes),
    )


def test_duplicate_ticks_are_ignored(repo):
    repo.add_ticks([_tick(), _tick()])
    repo.add_ticks([_tick()])
    assert len(repo.ticks()) == 1


def test_latest_ticks_keeps_old_oracle_tick(repo):
    repo.add_ticks([_tick(1.0, minutes=0, source="chainlink"), _tick(1.001, minutes=0), _tick(1.002, minutes=300)])
    latest = repo.latest_ticks("tether").set_index("source")
    assert latest.loc["chainlink", "price"] == 1.0
    assert latest.loc["coingecko", "price"] == 1.002


def test_recent_prices_in_time_order(repo):
    repo.add_ticks([_tick(1.0 + i / 1000, minutes=i) for i in range(5)])
    prices = repo.recent_prices("tether", "coingecko", 3)
    assert prices.tolist() == [1.002, 1.003, 1.004]


def test_latest_scores_per_coin_and_json_roundtrip(repo):
    repo.add_score(_score("tether", 10, 0))
    repo.add_score(_score("tether", 20, 5))
    repo.add_score(_score("dai", 5, 1))
    latest = repo.latest_scores().set_index("coin")
    assert latest.loc["tether", "score"] == 20
    assert latest.loc["tether", "factors"] == {"peg": 20}
    assert latest.loc["dai", "reasons"] == ["r"]
    assert str(latest.loc["tether", "computed_at"].tz) == "UTC"


def test_score_at_or_before(repo):
    repo.add_score(_score("tether", 10, 0))
    repo.add_score(_score("tether", 30, 60))
    assert repo.score_at_or_before("tether", NOW + timedelta(minutes=30)) == 10
    assert repo.score_at_or_before("tether", NOW - timedelta(minutes=1)) is None


def test_alerts_and_last_alert_time(repo):
    repo.add_alert(Alert(coin="dai", kind="source_divergence", severity="warning", message="m", created_at=NOW))
    assert repo.last_alert_time("dai", "source_divergence") == NOW
    assert repo.last_alert_time("dai", "level_change") is None
    assert len(repo.alerts(since=NOW - timedelta(hours=1))) == 1


def test_postgres_url_uses_psycopg3():
    assert normalize_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"
