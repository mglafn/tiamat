"""
test/test_api_routes.py
-----------------------
Deterministic route coverage for catalog, arbitrage filters, and stale-model errors.
"""

from pathlib import Path
import pytest

import src.api.main as api_main


def test_catalog_returns_all_paper_cards(api_client):
    response = api_client.get("/api/v1/catalog")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 5
    assert data[0] == {
        "uuid": "uuid-a",
        "name": "Alpha Winner",
        "set_code": "TST",
        "collector_number": "1",
    }


def test_catalog_returns_503_without_db(no_db_client):
    response = no_db_client.get("/api/v1/catalog")
    assert response.status_code == 503


def test_card_printings_resolves_variant_floor(api_client):
    response = api_client.get("/api/v1/card/printings/uuid-a")
    assert response.status_code == 200
    assert response.json() == [
        {
            "uuid": "uuid-a",
            "set_code": "TST",
            "collector_number": "1",
            "floor_price": 10.0,
            "edhrec_rank": 100,
        }
    ]


def test_card_history_normalizes_nonfoil_finish(api_client):
    response = api_client.get("/api/v1/card/history/uuid-a?finish=nonfoil&days=60")
    assert response.status_code == 200
    assert response.json() == [
        {
            "price_date": "2026-09-15",
            "price": 10.0,
            "sma_7": 10.0,
            "sma_30": 10.0,
            "daily_return_pct": 0.0,
        }
    ]


def test_card_summary_returns_market_aggregates(api_client):
    response = api_client.get("/api/v1/card/summary/uuid-a")
    assert response.status_code == 200
    assert response.json() == {
        "uuid": "uuid-a",
        "name": "Alpha Winner",
        "set_code": "TST",
        "collector_number": "1",
        "edhrec_rank": 100,
        "latest_price_date": "2026-09-15",
        "total_market_variants": 1,
        "floor_price": 10.0,
        "avg_price": 10.0,
        "ceiling_price": 10.0,
        "primary_vendor": "consensus",
        "primary_finish": "normal",
        "predicted_7d_price": None,
        "predicted_gain_pct": None,
    }


def test_card_summary_returns_404_for_unknown_uuid(api_client):
    response = api_client.get("/api/v1/card/summary/does-not-exist")
    assert response.status_code == 404


def test_arbitrage_filters_by_finish_and_min_spread(api_client):
    foil_res = api_client.get("/api/v1/arbitrage?min_spread=0&finish=foil&limit=5")
    assert foil_res.status_code == 200
    assert foil_res.json() == []

    high_spread_res = api_client.get("/api/v1/arbitrage?min_spread=10.0&limit=5")
    assert high_spread_res.status_code == 200
    assert high_spread_res.json() == []


def test_backtest_returns_503_on_corrupt_model_artifact(
    api_client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    corrupt_model = tmp_path / "corrupt.joblib"
    corrupt_model.write_bytes(b"")
    monkeypatch.setattr(api_main, "MODEL_PATH", corrupt_model)

    response = api_client.get("/api/v1/backtest?hurdle=8.0&sizing=kelly&filter_mode=cqr_veto")
    assert response.status_code == 503
    assert "stale or unreadable" in response.json()["detail"]


def test_backtest_validates_success_and_empty_schema_variants(
    api_client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from test.conftest import build_fixture_db

    success_res = api_client.get("/api/v1/backtest?hurdle=8.0&sizing=kelly&filter_mode=cqr_veto")
    assert success_res.status_code == 200
    success_data = success_res.json()
    assert success_data["status"] == "success"
    assert success_data["summary"]["total_trades"] == 1
    assert success_data["ablation"]["naive_trades"] >= 1

    empty_db = tmp_path / "empty_training.duckdb"
    build_fixture_db(empty_db, cards=())
    monkeypatch.setattr(api_main, "DB_PATH", empty_db)

    empty_res = api_client.get("/api/v1/backtest?hurdle=8.0&sizing=kelly&filter_mode=cqr_veto")
    assert empty_res.status_code == 200
    assert empty_res.json() == {
        "status": "empty",
        "message": "No historical instances in dataset",
    }


def test_forecast_returns_503_when_model_unloaded(no_model_client):
    response = no_model_client.get("/api/v1/forecast/uuid-a")
    assert response.status_code == 503
    assert "not loaded" in response.json()["detail"]


def test_catalog_routes_500_through_api_error_handler(
    api_client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import duckdb

    bare_db = tmp_path / "bare.duckdb"
    duckdb.connect(str(bare_db)).close()
    monkeypatch.setattr(api_main, "DB_PATH", bare_db)

    response = api_client.get("/api/v1/catalog")
    assert response.status_code == 500
    assert "Failed to query dim_cards" in response.json()["detail"]