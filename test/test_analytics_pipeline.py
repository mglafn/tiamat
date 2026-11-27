"""
test/test_analytics_pipeline.py
-------------------------------
Coverage for model training, buyer dip scanner, CPCV verifier, and CLI report renderers.
"""

from datetime import date, timedelta
from pathlib import Path
import duckdb
import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.isotonic import IsotonicRegression
from sklearn.tree import DecisionTreeRegressor

from src.analytics import scan_buyer_dips as scan_buyer_mod
from src.analytics import verify_buyer_dips as verify_buyer_mod
from src.analytics.backtest import run_arbitrage_backtest
from src.analytics.inference import load_forecast_bundle, predict_quantiles
from src.analytics.scan_market import scan_live_market
from src.analytics.train_forecast import train_dual_persona_engine
from src.cli import reports
from src.config import EVAL_CONFIG, FEATURE_COLS


def _build_buyer_test_model(model_path: Path) -> None:
    X_fit = pd.DataFrame(0.0, index=range(2), columns=FEATURE_COLS)
    X_fit["sma_ratio"] = [0.85, 1.20]
    X_fit["rarity_score"] = 1

    def _fit(targets: list[float]) -> DecisionTreeRegressor:
        tree = DecisionTreeRegressor(max_depth=2, random_state=42)
        tree.fit(X_fit, np.asarray(targets, dtype=np.float64))
        return tree

    q_models = {
        0.10: _fit([-5.0, -2.0]),
        0.50: _fit([0.0, 25.0]),
        0.90: _fit([0.0, 60.0]),
    }
    calibrator = IsotonicRegression(out_of_bounds="clip")
    calibrator.fit(np.array([0.0, 60.0]), np.array([0.05, 0.90]))

    joblib.dump(
        {
            "quantile_models": q_models,
            "isotonic_calibrator": calibrator,
            "optimal_tau_buyer": 0.40,
            "feature_cols": list(FEATURE_COLS),
            "metrics": {
                "mae_pct": 3.0,
                "prob_threshold": 0.40,
                "tau_buyer_radar": 0.40,
                "split_date": "2026-09-06",
            },
        },
        model_path,
    )


def _create_buyer_analytics_db(db_path: Path, dates: list[date]) -> None:
    int_cols = {"is_foil", "is_reserved", "is_land", "is_creature", "rarity_score"}
    feature_ddl = ", ".join(
        f"{col} {'INTEGER' if col in int_cols else 'DOUBLE'}" for col in FEATURE_COLS
    )
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute(
            f"""
            CREATE TABLE dim_cards (
                uuid VARCHAR, name VARCHAR, set_code VARCHAR, collector_number VARCHAR,
                rarity VARCHAR, edhrec_rank INTEGER, is_online_only BOOLEAN, is_reserved BOOLEAN
            );
            CREATE TABLE fact_card_features (
                uuid VARCHAR, vendor VARCHAR, finish VARCHAR, price_date DATE,
                current_price DOUBLE, sma_7 DOUBLE, sma_30 DOUBLE,
                microstructure_regime VARCHAR,
                {feature_ddl}
            );
            CREATE TABLE fact_training_dataset (
                uuid VARCHAR, vendor VARCHAR, finish VARCHAR, price_date DATE,
                current_price DOUBLE, target_return_7d_pct DOUBLE
            );
            """
        )
        conn.executemany(
            "INSERT INTO dim_cards VALUES (?, ?, 'TST', '1', 'rare', ?, false, false)",
            [
                ("floor-card", "Floor Staple", 100),
                ("knife-card", "Falling Knife", 200),
                ("spike-card", "Breakout Staple", 300),
            ],
        )

        # (uuid, price, sma_30, regime, sma_ratio, decay_3d, target_7d)
        specs = [
            ("floor-card", 15.0, 20.0, "CONFIRMED_LOCAL_BOTTOM", 0.80, -0.10, 4.0),
            ("knife-card", 10.0, 12.0, "FALLING_KNIFE", 0.85, -3.50, -8.0),
            ("spike-card", 10.0, 10.0, "NOISE_BOUND", 1.20, 0.20, 18.0),
        ]
        placeholders = ", ".join(["?"] * (8 + len(FEATURE_COLS)))
        for d in dates:
            for uuid, price, sma_30, regime, sma_ratio, decay_3d, target_7d in specs:
                feat_vals = []
                for col in FEATURE_COLS:
                    if col == "sma_ratio":
                        feat_vals.append(sma_ratio)
                    elif col == "price_decay_velocity_3d":
                        feat_vals.append(decay_3d)
                    elif col == "rarity_score":
                        feat_vals.append(1)
                    elif col in int_cols:
                        feat_vals.append(0)
                    else:
                        feat_vals.append(0.0)
                conn.execute(
                    f"INSERT INTO fact_card_features VALUES ({placeholders})",
                    [uuid, "consensus", "normal", d, price, price, sma_30, regime, *feat_vals],
                )
                conn.execute(
                    "INSERT INTO fact_training_dataset VALUES (?, 'consensus', 'normal', ?, ?, ?)",
                    [uuid, d, price, target_7d],
                )
    finally:
        conn.close()


def test_train_dual_persona_engine_produces_monotonic_bundle(tmp_path: Path):
    db_path = tmp_path / "train.duckdb"
    model_out = tmp_path / "trained.joblib"

    dates = [date(2026, 6, 1) + timedelta(days=i) for i in range(90)]
    _create_buyer_analytics_db(db_path, dates)

    # Add non-spike observations above $1.00 across all dates so Isotonic has both classes
    conn = duckdb.connect(str(db_path))
    try:
        int_cols = {"is_foil", "is_reserved", "is_land", "is_creature", "rarity_score"}
        placeholders = ", ".join(["?"] * (8 + len(FEATURE_COLS)))
        for d in dates:
            feat_vals = [
                0.95 if col == "sma_ratio" else (1 if col == "rarity_score" else (0 if col in int_cols else 0.0))
                for col in FEATURE_COLS
            ]
            conn.execute(
                f"INSERT INTO fact_card_features VALUES ({placeholders})",
                ["flat-card", "consensus", "normal", d, 5.0, 5.0, 5.0, "NOISE_BOUND", *feat_vals],
            )
            conn.execute(
                "INSERT INTO fact_training_dataset VALUES ('flat-card', 'consensus', 'normal', ?, 5.0, 0.0)",
                [d],
            )
    finally:
        conn.close()

    train_dual_persona_engine(db_path=db_path, model_output_path=model_out)

    assert model_out.exists()
    bundle = load_forecast_bundle(model_out)
    assert bundle.has_full_quantiles is True
    assert 0.20 <= bundle.tau_buyer_radar <= 0.75
    assert bundle.split_date is not None

    X_sample = pd.DataFrame(0.0, index=range(2), columns=list(bundle.feature_cols))
    X_sample["sma_ratio"] = [0.85, 1.20]
    preds = predict_quantiles(bundle, X_sample)
    assert np.all(preds.q10 <= preds.q50)
    assert np.all(preds.q50 <= preds.q90)


def test_scan_buyer_dips_classifies_floors_breakouts_and_knives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_path = tmp_path / "buyer.duckdb"
    model_path = tmp_path / "buyer_model.joblib"
    _create_buyer_analytics_db(db_path, [date(2026, 9, 10)])
    _build_buyer_test_model(model_path)

    captured: dict = {}

    def _capture_report(total_df, floor_df, breakout_df, knife_df, min_discount, tau, top_n):
        captured["total"] = total_df
        captured["floor"] = floor_df["uuid"].tolist()
        captured["breakout"] = breakout_df["uuid"].tolist()
        captured["knife"] = knife_df["uuid"].tolist()
        captured["min_discount"] = min_discount
        captured["tau"] = tau

    monkeypatch.setattr(scan_buyer_mod, "render_buyer_report", _capture_report)
    scan_buyer_mod.scan_buyer_dips(
        min_discount_pct=8.0,
        max_edhrec_rank=1500,
        min_price=1.50,
        db_path=db_path,
        model_path=model_path,
    )

    assert captured["floor"] == ["floor-card"]
    assert captured["breakout"] == ["spike-card"]
    assert captured["knife"] == ["knife-card"]


@pytest.mark.placeholder_policy
def test_verify_buyer_dips_computes_cpcv_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_path = tmp_path / "cpcv.duckdb"
    model_path = tmp_path / "cpcv_model.joblib"
    dates = [date(2026, 9, 1) + timedelta(days=i) for i in range(10)]
    _create_buyer_analytics_db(db_path, dates)
    _build_buyer_test_model(model_path)

    captured: dict = {}

    def _capture_scorecard(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(verify_buyer_mod, "render_cpcv_scorecard", _capture_scorecard)
    verify_buyer_mod.run_cpcv_buyer_verification(db_path=db_path, model_path=model_path)

    assert captured["total_instances"] == 30
    assert captured["total_floor_entries"] == 10
    assert captured["floor_acc"] == pytest.approx(100.0)
    assert captured["floor_avg"] == pytest.approx(4.0)
    assert captured["total_knife_vetoes"] == 10
    assert captured["knife_acc"] == pytest.approx(100.0)
    assert captured["knife_avg"] == pytest.approx(-8.0)
    assert captured["total_radar_alerts"] == 5
    assert captured["radar_acc"] == pytest.approx(100.0)
    assert captured["radar_avg"] == pytest.approx(18.0)
    assert captured["buyer_alpha"] == pytest.approx(25.0)
    assert captured["dar"] == pytest.approx(100.0)
    assert captured["fir"] == pytest.approx(100.0)


def test_cli_reports_render_without_error(
    fixture_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
):
    db_path, model_path = fixture_env
    backtest_payload = run_arbitrage_backtest(
        min_net_roi_pct=8.0,
        sizing="kelly",
        db_path=db_path,
        model_path=model_path,
        as_dict=True,
    )
    scan_payload = scan_live_market(
        min_net_roi_pct=8.0,
        min_spread=0.0,
        sizing="kelly",
        db_path=db_path,
        model_path=model_path,
        as_dict=True,
    )

    from rich.console import Console

    recorded_console = Console(record=True, width=120)
    monkeypatch.setattr(reports, "console", recorded_console)

    reports.render_terminal_scorecard(backtest_payload)
    reports.render_market_scan_report(scan_payload)

    sample_df = pd.DataFrame(
        [
            {
                "name": "Floor Staple",
                "set_code": "TST",
                "finish": "normal",
                "edhrec_rank": 100,
                "current_price": 15.0,
                "buyer_landed_cost": 16.275,
                "sma_30": 20.0,
                "discount_sma30_pct": 25.0,
                "dollar_savings": 5.0,
                "price_decay_velocity_3d": -0.1,
                "move_prob": 0.9,
                "pred_spike_pct": 25.0,
            }
        ]
    )
    reports.render_buyer_report(sample_df, sample_df, sample_df, sample_df, 8.0, 0.40, 8)
    reports.render_cpcv_scorecard(
        total_instances=30,
        total_floor_entries=10,
        floor_acc=100.0,
        floor_avg=4.0,
        total_knife_vetoes=10,
        knife_acc=100.0,
        knife_avg=-8.0,
        total_radar_alerts=5,
        radar_acc=100.0,
        radar_avg=18.0,
        buyer_alpha=25.0,
        dar=100.0,
        fir=100.0,
        cfg=EVAL_CONFIG,
    )

    output = recorded_console.export_text()
    assert "Alpha Winner" in output
    assert "Floor Staple" in output
    assert "CPCV" in output or "COMBINATORIAL PURGED" in output