from src.settings import COINS
from src.sources import chainlink, coingecko, defillama
from src.sources.attestations import latest_attestations


def _word(value: int, signed=False) -> str:
    return value.to_bytes(32, "big", signed=signed).hex()


def test_chainlink_decodes_latest_round_data():
    result = "0x" + _word(1) + _word(99_983_129, signed=True) + _word(0) + _word(1_765_000_000) + _word(1)
    price, updated = chainlink.decode_latest_round_data(result)
    assert price == 0.99983129
    assert updated.year == 2025


def test_chainlink_source_maps_batch_responses(monkeypatch):
    result = "0x" + _word(1) + _word(100_010_000, signed=True) + _word(0) + _word(1_765_000_000) + _word(1)
    monkeypatch.setattr(chainlink, "request_json", lambda *a, **k: [{"id": 0, "result": result}, {"id": 2, "error": {}}])
    ticks = chainlink.ChainlinkSource().fetch_prices(COINS)
    assert [(t.coin, t.price) for t in ticks] == [("tether", 1.0001)]


def test_coingecko_parses_markets(monkeypatch):
    payload = [
        {"id": "tether", "current_price": 0.9995, "total_volume": 5e10, "market_cap": 1.7e11, "last_updated": "2026-01-01T00:00:00.000Z"},
        {"id": "unrelated", "current_price": 5},
        {"id": "dai", "current_price": None},
    ]
    monkeypatch.setattr(coingecko, "request_json", lambda *a, **k: payload)
    ticks = coingecko.CoinGeckoSource().fetch_prices(COINS)
    assert len(ticks) == 1
    assert ticks[0].volume_24h == 5e10
    assert ticks[0].event_time.isoformat() == "2026-01-01T00:00:00+00:00"


def test_defillama_supply_and_price(monkeypatch):
    payload = {
        "peggedAssets": [
            {"gecko_id": "usd-coin", "price": 0.9999, "circulating": {"peggedUSD": 6.8e10}},
            {"gecko_id": "other", "price": 1, "circulating": {"peggedUSD": 1}},
        ]
    }
    monkeypatch.setattr(defillama, "request_json", lambda *a, **k: payload)
    src = defillama.DefiLlamaSource()
    assert src.fetch_supply(COINS) == {"usd-coin": 6.8e10}
    assert [t.coin for t in src.fetch_prices(COINS)] == ["usd-coin"]


def test_attestations_csv_latest_row_wins(tmp_path):
    path = tmp_path / "att.csv"
    path.write_text(
        "coin,attested_at,total_reserves,total_liabilities,composition_json,source_url\n"
        'tether,2025-09-30,100,95,"{""tbills"": 80, ""cash"": 20}",https://example.com/q3\n'
        "tether,2025-12-31,110,100,,https://example.com/q4\n"
    )
    att = latest_attestations(path)["tether"]
    assert att.total_reserves == 110
    assert att.composition == {}
    assert latest_attestations(tmp_path / "nope.csv") == {}
