"""
backend/tests/test_api.py
-------------------------
API routes for health, watchlist signals, model metadata, search, history, and forecasts.
"""

from datetime import date, timedelta

import duckdb

from tests.conftest import FIXTURE_DATE
from tiamat.config import FEATURE_COLS, QUOTE_MAX_STALENESS_DAYS
from tiamat.model import METADATA_SCHEMA_VERSION


def test_health_endpoint(api_client):
    live = api_client.get("/health")
    assert live.status_code == 200
    snapshot_age_days = (date.today() - date.fromisoformat(FIXTURE_DATE)).days
    assert live.json() == {
        "status": "healthy",
        "db_connected": True,
        "model_loaded": True,
        "snapshot_date": FIXTURE_DATE,
        "snapshot_stale": snapshot_age_days > QUOTE_MAX_STALENESS_DAYS,
    }


def test_health_endpoint_degraded(no_db_client):
    assert no_db_client.get("/health").json() == {
        "status": "degraded",
        "db_connected": False,
        "model_loaded": False,
        "snapshot_date": None,
        "snapshot_stale": False,
    }


def test_missing_forecast_snapshot_degrades_health(no_forecast_client):
    assert no_forecast_client.get("/health").json() == {
        "status": "degraded",
        "db_connected": True,
        "model_loaded": False,
        "snapshot_date": None,
        "snapshot_stale": False,
    }
    assert no_forecast_client.get("/api/v1/signals").status_code == 503
    assert no_forecast_client.get("/api/v1/forecast/uuid-a?finish=normal").status_code == 503


def test_missing_model_returns_503(no_model_client):
    assert no_model_client.get("/health").json() == {
        "status": "degraded",
        "db_connected": True,
        "model_loaded": False,
        "snapshot_date": None,
        "snapshot_stale": False,
    }
    assert no_model_client.get("/api/v1/model").status_code == 503
    assert no_model_client.get("/api/v1/forecast/uuid-a?finish=normal").status_code == 503


def test_docs_redirect(api_client):
    response = api_client.get("/", follow_redirects=False)
    assert response.status_code in [302, 307]
    assert response.headers["location"] == "/docs"


def test_signals_and_model_info_endpoints(api_client):
    res = api_client.get("/api/v1/signals?sort=spike_prob&limit=10")
    assert res.status_code == 200
    rows = res.json()
    assert len(rows) == 5
    assert rows[0]["uuid"] in {"uuid-a", "uuid-e"}
    assert "q50_pct" not in rows[0]
    assert len(api_client.get("/api/v1/signals?min_price=20").json()) == 1
    expensive_first = api_client.get("/api/v1/signals?sort=current_price").json()
    assert expensive_first[0]["current_price"] == 60.0
    assert api_client.get("/api/v1/signals?finish=invalid").status_code == 422
    assert api_client.get("/api/v1/signals?sort=band_width").status_code == 422

    info = api_client.get("/api/v1/model")
    assert info.status_code == 200
    payload = info.json()
    assert payload["schema_version"] == METADATA_SCHEMA_VERSION
    assert payload["trained_at"] == "2026-09-15T00:00:00+00:00"
    assert set(payload["baselines"]) == {"raw_vol_14d", "xgb_vol_only"}
    assert len(payload["feature_importances"]) == len(FEATURE_COLS)
    assert len(payload["lift_buckets"]) == 5
    assert len(payload["calibration_bins"]) >= 1
    assert {p["preset"] for p in payload["fee_presets"]} == {"gross", "marketplace"}


def test_search_validation_wildcards_and_forecast_backing(api_client, fixture_db):
    assert api_client.get("/api/v1/search?name=a").status_code == 422
    assert api_client.get("/api/v1/search?name=%20%20").status_code == 422
    assert api_client.get("/api/v1/search?name=Alpha&limit=0").status_code == 422
    assert api_client.get("/api/v1/search?name=Al_ha").json() == []
    assert api_client.get("/api/v1/search?name=100%25").json() == []

    conn = duckdb.connect(str(fixture_db))
    try:
        conn.execute(
            "INSERT INTO dim_cards VALUES "
            "('uuid-bulk', 'Alpha Bulk', 'TST', '97', 'common', false), "
            "('uuid-bang', 'Bang! Card', 'TST', '77', 'rare', false), "
            "('uuid-online', 'Bang! Online', 'TST', '78', 'rare', true), "
            "('uuid-old', 'Bang! Stale', 'TST', '79', 'rare', false)"
        )
        conn.executemany(
            "INSERT INTO fact_forecasts VALUES (?, 'normal', ?, ?, ?)",
            [
                ("uuid-bang", FIXTURE_DATE, 5.00, 0.25),
                ("uuid-online", FIXTURE_DATE, 5.00, 0.25),
                ("uuid-old", "2026-09-01", 5.00, 0.25),
            ],
        )
    finally:
        conn.close()

    # Unforecasted bulk card (<$1) is absent from search results.
    assert [r["uuid"] for r in api_client.get("/api/v1/search?name=Alpha").json()] == ["uuid-a"]
    search_rows = api_client.get("/api/v1/search?name=Bang%21").json()
    assert search_rows == [
        {
            "uuid": "uuid-bang",
            "name": "Bang! Card",
            "set_code": "TST",
            "collector_number": "77",
            "finish": "normal",
            "current_price": 5.0,
        }
    ]


def test_card_history_and_summary(api_client):
    history = api_client.get("/api/v1/card/history/uuid-a?finish=normal&days=60")
    assert history.status_code == 200
    assert history.json() == [{"price_date": FIXTURE_DATE, "price": 10.0, "sma_7": 10.0}]
    assert api_client.get("/api/v1/card/history/does-not-exist").status_code == 404
    assert api_client.get("/api/v1/card/history/uuid-a?finish=invalid").status_code == 422
    assert api_client.get("/api/v1/card/history/uuid-a?days=0").status_code == 422
    assert api_client.get("/api/v1/card/history/uuid-a?days=731").status_code == 422

    summary = api_client.get("/api/v1/card/summary/uuid-a")
    assert summary.status_code == 200
    assert summary.json() == {
        "uuid": "uuid-a",
        "name": "Alpha Winner",
        "set_code": "TST",
        "collector_number": "1",
    }
    assert api_client.get("/api/v1/card/summary/does-not-exist").status_code == 404


def test_forecast_contract_rarity_and_wall_clock_staleness(api_client, fixture_db):
    fresh_date = date.today().isoformat()
    aged_date = (date.today() - timedelta(days=60)).isoformat()
    conn = duckdb.connect(str(fixture_db))
    try:
        conn.execute(
            "UPDATE fact_forecasts SET price_date = ? WHERE uuid = 'uuid-a'",
            [fresh_date],
        )
        conn.execute(
            "UPDATE fact_card_features SET price_date = ? WHERE uuid = 'uuid-a'",
            [fresh_date],
        )
    finally:
        conn.close()

    res = api_client.get("/api/v1/forecast/uuid-a?finish=normal")
    assert res.status_code == 200
    assert res.json() == {
        "uuid": "uuid-a",
        "finish": "normal",
        "rarity": "rare",
        "asof_date": fresh_date,
        "is_stale": False,
        "current_price": 10.0,
        "spike_prob": 1.0,
        "spike_prob_threshold": 0.4,
        "features": {
            "volatility_14d": 0.0,
            "price_vs_sma7_pct": 0.0,
            "daily_return_pct": 0.0,
            "slope_3obs_pct_per_day": 0.25,
            "sma_ratio": 1.15,
            "vendor_delta_7d": 0.0,
            "bid_ask_spread_ratio": 0.0,
            "spread_velocity_7d": 0.0,
            "is_foil": 0.0,
            "rarity_score": 0.0,
        },
    }

    # special rarity passes through directly instead of displaying as "common".
    special_res = api_client.get("/api/v1/forecast/uuid-c?finish=normal")
    assert special_res.status_code == 200
    assert special_res.json()["rarity"] == "special"

    # Aging ALL forecasts by 60 days makes both /health and is_stale agree on stale.
    conn = duckdb.connect(str(fixture_db))
    try:
        conn.execute("UPDATE fact_forecasts SET price_date = ?", [aged_date])
    finally:
        conn.close()
    assert api_client.get("/health").json()["snapshot_stale"] is True
    assert api_client.get("/api/v1/forecast/uuid-a?finish=normal").json()["is_stale"] is True
    # Signals list remains relative to DB max so paused ETL does not empty it.
    assert len(api_client.get("/api/v1/signals").json()) == 5
    assert api_client.get("/api/v1/forecast/uuid-a?finish=invalid").status_code == 422


def test_relative_stale_row_excluded_from_signals_and_empty_forecasts(api_client, fixture_db):
    assert api_client.get("/api/v1/signals?finish=foil").json() == []
    conn = duckdb.connect(str(fixture_db))
    try:
        conn.execute(
            "UPDATE fact_forecasts SET price_date = DATE '2026-09-01' WHERE uuid = 'uuid-a'"
        )
    finally:
        conn.close()

    uuids = {row["uuid"] for row in api_client.get("/api/v1/signals").json()}
    assert "uuid-a" not in uuids
    assert api_client.get("/api/v1/forecast/uuid-a?finish=normal").json()["is_stale"] is True

    conn = duckdb.connect(str(fixture_db))
    try:
        conn.execute("DELETE FROM fact_forecasts")
    finally:
        conn.close()
    assert api_client.get("/health").json() == {
        "status": "degraded",
        "db_connected": True,
        "model_loaded": False,
        "snapshot_date": None,
        "snapshot_stale": False,
    }
