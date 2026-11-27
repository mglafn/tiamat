"""
test/test_characterization.py
-----------------------------
Deterministic fixture-DB characterization tests covering get_forecast,
scan_live_market, and run_arbitrage_backtest.
"""

from pathlib import Path
import pytest

from src.analytics.backtest import run_arbitrage_backtest
from src.analytics.scan_market import scan_live_market


@pytest.mark.placeholder_policy
def test_characterize_get_forecast_alpha_and_pro_flag(api_client):
    res_ok = api_client.get("/api/v1/forecast/uuid-a?finish=normal&is_pro=false")
    assert res_ok.status_code == 200
    ok = res_ok.json()
    assert ok["predicted_7d_price"] == 15.00
    # HQ-03 PLACEHOLDER: $12.13 Direct payout * 0.985 kappa = $11.95
    assert ok["expected_net_payout"] == 11.95
    assert ok["net_expected_roi_pct"] == 9.49
    # HQ-02 PLACEHOLDER: floor($50.00 / $10.912) = 4 units
    assert ok["allocated_kelly_units"] == 4
    assert ok["is_dead_zone_clamped"] is False
    # HQ-01 PLACEHOLDER: passes Buyer Radar tau_buyer_radar = 0.40
    assert ok["is_defensive_vetoed"] is False
    assert ok["veto_reasons"] == []

    res_pro = api_client.get("/api/v1/forecast/uuid-a?finish=normal&is_pro=true")
    assert res_pro.status_code == 200
    pro = res_pro.json()
    # HQ-03 PLACEHOLDER: $11.76 Direct Pro payout * 0.985 kappa = $11.58
    assert pro["expected_net_payout"] == 11.58
    assert pro["net_expected_roi_pct"] == 6.15
    assert pro["is_defensive_vetoed"] is True
    assert any("Net ROI Below Hurdle" in r for r in pro["veto_reasons"])


@pytest.mark.placeholder_policy
def test_characterize_get_forecast_knife_and_floor_vetoes(api_client):
    knife = api_client.get("/api/v1/forecast/uuid-b").json()
    assert knife["is_defensive_vetoed"] is True
    assert any("Falling Knife" in r for r in knife["veto_reasons"])

    floor = api_client.get("/api/v1/forecast/uuid-c").json()
    assert floor["cqr_lpb"] == -22.0
    assert floor["allocated_kelly_units"] == 0
    assert floor["is_defensive_vetoed"] is True
    assert any("Downside Floor Breach" in r for r in floor["veto_reasons"])


@pytest.mark.fee_contract
@pytest.mark.placeholder_policy
def test_characterize_get_forecast_dead_zone_clamping(api_client):
    dead = api_client.get("/api/v1/forecast/uuid-d").json()
    assert dead["predicted_7d_price"] == 2.56
    assert dead["is_dead_zone_clamped"] is True
    # HQ-03 PLACEHOLDER: $1.25 clamped Direct payout * 0.985 kappa = $1.23
    assert dead["expected_net_payout"] == 1.23


@pytest.mark.placeholder_policy
def test_characterize_get_forecast_capital_cap_veto(api_client):
    cap = api_client.get("/api/v1/forecast/uuid-e").json()
    # HQ-02 PLACEHOLDER: basis exceeds $50.00 capital ceiling
    assert cap["allocated_kelly_units"] == 0
    assert cap["is_defensive_vetoed"] is True
    assert any("Capital Ceiling" in r for r in cap["veto_reasons"])


@pytest.mark.placeholder_policy
def test_characterize_scan_live_market(fixture_env: tuple[Path, Path]):
    db_path, model_path = fixture_env
    payload = scan_live_market(
        min_net_roi_pct=8.0,
        min_spread=0.0,
        sizing="kelly",
        is_pro=False,
        db_path=db_path,
        model_path=model_path,
        as_dict=True,
    )

    assert payload["status"] == "success"
    assert payload["funnel"] == {
        "Total Scanned Active SKUs": 5,
        "Stage 1 Spike Mover (τ)": 5,
        "q10 Downside Floor Passed": 4,
        "Set Decay Filter Passed": 3,
        "Net ROI Hurdle Cleared": 1,
    }
    assert [r["uuid"] for r in payload["directional_alpha"]] == ["uuid-a"]
    assert payload["directional_alpha"][0]["allocated_units"] == 4
    assert {r["uuid"] for r in payload["vetoed_traps"]} == {
        "uuid-b",
        "uuid-c",
        "uuid-d",
        "uuid-e",
    }
    assert len(payload["spatial_arbitrage"]) == 1
    assert payload["spatial_arbitrage"][0]["uuid"] == "uuid-a"


@pytest.mark.placeholder_policy
def test_characterize_backtest_holdout(fixture_env: tuple[Path, Path]):
    db_path, model_path = fixture_env
    payload = run_arbitrage_backtest(
        min_net_roi_pct=8.0,
        sizing="kelly",
        is_pro=False,
        db_path=db_path,
        model_path=model_path,
        as_dict=True,
    )

    assert payload["status"] == "success"
    assert payload["summary"]["total_trades"] == 1
    assert payload["summary"]["win_trades"] == 1
    assert payload["summary"]["loss_trades"] == 0
    # HQ-02 / HQ-03 PLACEHOLDER: 4 units * $10.912 basis; realized 55% gain * 0.985 kappa
    assert payload["summary"]["total_capital"] == 43.65
    assert payload["summary"]["total_net_profit"] == 5.92
    assert payload["summary"]["portfolio_roi"] == 13.56
    assert payload["top_trades"][0]["uuid"] == "uuid-a"
    assert payload["worst_trades"] == []