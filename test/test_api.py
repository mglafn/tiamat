from src.analytics.condition import evaluate_condition_haircut
from src.analytics.sizing import calculate_position_size
from src.api.main import (
    ALLOWED_FEATURE_COLS,
    app,
    sanitize_features_for_inference,
)
from src.pricing.fees import calculate_direct_payout


def test_health_endpoint(api_client):
    assert app.title
    live = api_client.get("/health")
    assert live.status_code == 200
    assert live.json() == {"status": "healthy", "db_connected": True, "model_loaded": True}


def test_health_endpoint_degraded(no_db_client):
    degraded = no_db_client.get("/health")
    assert degraded.status_code == 200
    assert degraded.json() == {"status": "degraded", "db_connected": False, "model_loaded": False}


def test_docs_redirect(api_client):
    response = api_client.get("/", follow_redirects=False)
    assert response.status_code in [302, 307]
    assert response.headers["location"] == "/docs"


def test_search_validation(api_client):
    short_res = api_client.get("/api/v1/search?name=a")
    assert short_res.status_code == 422

    ok_res = api_client.get("/api/v1/search?name=Alpha")
    assert ok_res.status_code == 200
    rows = ok_res.json()
    assert len(rows) == 1
    assert rows[0]["uuid"] == "uuid-a"


def test_arbitrage_endpoint_contract(api_client):
    response = api_client.get("/api/v1/arbitrage?min_spread=0&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 1
    item = data[0]
    assert item["uuid"] == "uuid-a"
    assert "tcg_price" in item
    assert "ck_price" in item
    assert "price_spread" in item
    assert "spread_pct" in item


def test_direct_payout_schedule():
    assert calculate_direct_payout(0.35) == 0.00
    assert calculate_direct_payout(1.00) == 0.50
    assert calculate_direct_payout(2.00) == 1.00
    assert calculate_direct_payout(2.49) == 1.25
    assert calculate_direct_payout(5.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=False) == 3.30
    assert calculate_direct_payout(5.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=True) == 3.17
    assert calculate_direct_payout(100.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=False) == 87.24
    assert calculate_direct_payout(100.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=True) == 84.74
    assert calculate_direct_payout(1000.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=False) == 897.00
    assert calculate_direct_payout(1000.00, tax_rate=0.075, clamp_dead_zone=False, is_pro=True) == 872.00


def test_dead_zone_clamping():
    unclamped_payout = calculate_direct_payout(2.50, clamp_dead_zone=False)
    assert unclamped_payout < 1.15
    clamped_payout = calculate_direct_payout(2.50, clamp_dead_zone=True)
    assert clamped_payout == 1.25
    assert calculate_direct_payout(2.68, clamp_dead_zone=False, is_pro=True) < 1.25
    assert calculate_direct_payout(2.68, clamp_dead_zone=True, is_pro=True) == 1.25
    assert calculate_direct_payout(2.75, clamp_dead_zone=True, is_pro=True) == 1.25
    assert calculate_direct_payout(2.76, clamp_dead_zone=True, is_pro=True) == 1.25


def test_condition_risk_haircut_and_sizing():
    haircut = evaluate_condition_haircut(10.00)
    assert 0.80 <= haircut <= 1.00
    assert calculate_position_size(20.0, -5.0, 10.0) >= 1
    assert calculate_position_size(20.0, -25.0, 10.0) == 0


def test_feature_sanitization_types_and_defaults():
    dummy_vals = (None,) * len(ALLOWED_FEATURE_COLS)
    df = sanitize_features_for_inference(list(ALLOWED_FEATURE_COLS), dummy_vals)
    assert len(df) == 1
    assert not df.isna().any().any()
    assert df["sma_ratio"].iloc[0] == 1.0
    assert df["bid_ask_spread_pct"].iloc[0] == 1.0
    assert df["volatility_14d"].iloc[0] == 0.0
    assert df["price_decay_velocity_3d"].iloc[0] == 0.0
    assert df["amihud_illiquidity_30d"].iloc[0] == 0.0
    assert df["is_foil"].dtype == int
    assert df["is_reserved"].dtype == int


def test_backtest_endpoint_contract(api_client):
    response = api_client.get("/api/v1/backtest?hurdle=8.0&sizing=kelly&filter_mode=cqr_veto")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "success"
    assert "params" in data
    assert "summary" in data
    assert "funnel" in data
    assert "top_trades" in data
    assert "worst_trades" in data