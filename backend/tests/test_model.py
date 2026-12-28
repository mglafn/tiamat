"""
backend/tests/test_model.py
---------------------------
Coverage for spike classifier training, baselines, calibration, fee tiers,
temporal splits, walk-forward fold generation, and snapshot scoring.
"""

import json
import math
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from scripts.walk_forward import _build_folds
from tests.conftest import (
    FIXTURE_CARDS,
    INT_FEATURES,
    build_fixture_classifier,
    create_feature_and_training_tables,
)
from tiamat.config import FEATURE_COLS, SPIKE_RETURN_PCT
from tiamat.metrics import (
    best_fbeta_threshold,
    compute_calibration_bins,
    compute_lift_buckets,
    daily_top_k_precision,
    summarize_entry_price_tiers,
    summarize_fee_presets,
    top_fraction_precision,
)
from tiamat.model import (
    METADATA_SCHEMA_VERSION,
    fill_feature_defaults,
    score_latest_snapshot,
    split_by_time,
    train_and_score,
)


def _create_training_db(db_path: Path, dates: list[date]) -> None:
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute("CREATE TYPE price_finish AS ENUM ('normal', 'foil', 'etched')")
        create_feature_and_training_tables(conn)
        specs = [
            ("floor-card", 15.0, 0.80, -0.10, 4.0),
            ("drop-card", 10.0, 0.85, -3.50, -8.0),
            ("spike-card", 10.0, 1.20, 0.20, 18.0),
            ("flat-card", 5.0, 0.95, 0.0, 0.0),
        ]
        placeholders = ", ".join(["?"] * (5 + len(FEATURE_COLS)))
        for d in dates:
            target_d = d + timedelta(days=7)
            for uuid, price, sma_ratio, slope_3d, target_7d in specs:
                feat_vals = [
                    sma_ratio
                    if col == "sma_ratio"
                    else (
                        slope_3d
                        if col == "slope_3obs_pct_per_day"
                        else (0 if col in INT_FEATURES else 0.0)
                    )
                    for col in FEATURE_COLS
                ]
                conn.execute(
                    f"INSERT INTO fact_card_features VALUES ({placeholders})",
                    [uuid, "normal", d, price, price, *feat_vals],
                )
                future_p = round(price * (1.0 + target_7d / 100.0), 2)
                conn.execute(
                    "INSERT INTO fact_training_dataset VALUES (?, 'normal', ?, ?, ?, ?, ?)",
                    [uuid, d, target_d, price, future_p, target_7d],
                )
    finally:
        conn.close()


def test_fill_feature_defaults_preserves_nan_and_defaults_rarity_zero():
    dummy = pd.DataFrame([dict.fromkeys(FEATURE_COLS)])
    out = fill_feature_defaults(dummy, FEATURE_COLS)
    assert out["sma_ratio"].iloc[0] == 1.0
    assert out["rarity_score"].iloc[0] == 0
    assert out["is_foil"].dtype == int
    assert pd.isna(out["bid_ask_spread_ratio"].iloc[0])
    assert pd.isna(out["spread_velocity_7d"].iloc[0])


def test_best_fbeta_threshold_no_arbitrary_clamp():
    y = np.array([0, 0, 1, 1])
    probs = np.array([0.1, 0.2, 0.85, 0.90])
    threshold = best_fbeta_threshold(y, probs, beta=0.5)
    assert threshold == pytest.approx(0.85)
    assert best_fbeta_threshold(np.zeros(4), probs, beta=0.5) == pytest.approx(0.20)


def test_ranking_calibration_and_fee_tier_helpers():
    y_bin = np.array([1, 1, 0, 0, 1, 0])
    scores = np.array([0.9, 0.8, 0.7, 0.2, 0.1, 0.05])
    dates = np.array(["2026-09-01"] * 3 + ["2026-09-02"] * 3)
    assert top_fraction_precision(y_bin, scores, 0.5) == pytest.approx(66.6667, abs=1e-3)
    assert daily_top_k_precision(y_bin, scores, dates, k=1) == pytest.approx(50.0)

    tied_a = top_fraction_precision(np.array([1, 1, 0, 0]), np.array([0.9, 0.5, 0.5, 0.5]), 0.5)
    tied_b = top_fraction_precision(np.array([0, 0, 1, 1]), np.array([0.5, 0.5, 0.5, 0.9]), 0.5)
    assert tied_a == pytest.approx(200.0 / 3.0)
    assert tied_b == pytest.approx(200.0 / 3.0)
    assert daily_top_k_precision(
        np.array([1, 0, 0, 1]),
        np.array([0.5, 0.5, 0.5, 0.5]),
        np.array(["2026-09-01"] * 4),
        k=2,
    ) == pytest.approx(50.0)

    bins, brier, bss, ece = compute_calibration_bins(y_bin, scores)
    assert sum(b["count"] for b in bins) == len(y_bin)
    assert math.isfinite(brier) and math.isfinite(bss) and math.isfinite(ece)

    entry = np.array([1.0, 4.99, 5.0, 19.99, 20.0])
    future = np.array([2.0, 5.0, 6.0, 20.0, 21.0])
    tiers = summarize_entry_price_tiers(entry, future)
    assert [(t["tier"], t["count"]) for t in tiers] == [("$1-$5", 2), ("$5-$20", 2), ("$20+", 1)]
    presets = summarize_fee_presets(np.array([]), np.array([]))
    assert [p["preset"] for p in presets] == ["gross", "marketplace"]
    assert all(p["mean_return_pct"] == 0.0 for p in presets)


def test_train_and_score_refits_all_rows_and_records_baselines(tmp_path: Path):
    db_path = tmp_path / "train.duckdb"
    dates = [date(2026, 6, 1) + timedelta(days=i) for i in range(90)]
    _create_training_db(db_path, dates)

    meta = train_and_score(db_path=db_path)

    assert meta.schema_version == METADATA_SCHEMA_VERSION
    assert meta.spike_return_pct == SPIKE_RETURN_PCT
    assert meta.serving_train_rows > meta.train_rows
    assert set(meta.baselines) == {"raw_vol_14d", "xgb_vol_only"}
    assert len(meta.feature_importances) == len(FEATURE_COLS)
    assert len(meta.lift_buckets) == 5
    assert len(meta.calibration_bins) >= 1
    assert {p["preset"] for p in meta.fee_presets} == {"gross", "marketplace"}
    assert math.isfinite(meta.metrics["pr_auc"])

    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        cols = {row[0] for row in conn.execute("DESCRIBE fact_forecasts").fetchall()}
        assert cols == {"uuid", "finish", "price_date", "current_price", "spike_prob"}
        snapshot_count = conn.execute("SELECT COUNT(*) FROM fact_forecasts").fetchone()[0]
        metadata_json = conn.execute("SELECT payload_json FROM dim_model_metadata").fetchone()[0]
    finally:
        conn.close()
    assert snapshot_count == 4
    saved = json.loads(metadata_json)
    assert saved["trained_at"] == meta.trained_at
    assert saved["serving_train_rows"] == meta.serving_train_rows


def test_split_by_time_embargo_minimum_span_and_no_return_clip():
    short_df = pd.DataFrame(
        {
            "price_date": pd.to_datetime([date(2026, 6, 1) + timedelta(days=i) for i in range(44)]),
            "current_price": [10.0] * 44,
            "future_price": [10.0] * 44,
            "target_return_7d_pct": [0.0] * 44,
        }
    )
    for col in FEATURE_COLS:
        short_df[col] = 0.0
    with pytest.raises(ValueError, match="at least 45"):
        split_by_time(short_df, embargo_days=14)

    returns = np.linspace(-10, 20, 90)
    returns[0] = -80.0
    returns[1] = 350.0
    df = pd.DataFrame(
        {
            "price_date": pd.to_datetime([date(2026, 6, 1) + timedelta(days=i) for i in range(90)]),
            "current_price": [10.0] * 90,
            "future_price": np.maximum(0.01, 10.0 * (1.0 + returns / 100.0)),
            "target_return_7d_pct": returns,
        }
    )
    for col in FEATURE_COLS:
        df[col] = 0.0
    split = split_by_time(df, embargo_days=14)
    assert pd.Timestamp(split.train_date_range[1]) + pd.Timedelta(days=14) < pd.Timestamp(
        split.val_date_range[0]
    )
    assert pd.Timestamp(split.val_date_range[1]) + pd.Timedelta(days=14) < pd.Timestamp(
        split.test_date_range[0]
    )
    # Extreme real spikes/crashes are retained for the binary classifier.
    assert -80.0 in split.y_train.to_numpy()
    assert 350.0 in split.y_train.to_numpy()


def test_walk_forward_build_folds_and_zero_scored_rows(tmp_path: Path):
    d_min = pd.Timestamp("2026-06-01")
    d_max = pd.Timestamp("2026-09-10")  # 102 inclusive days
    specs = _build_folds(
        d_min,
        d_max,
        folds=3,
        test_days=14,
        val_days=14,
        min_train_days=30,
        embargo_days=8,
    )
    assert len(specs) == 3
    assert specs[-1].test_end == d_max
    assert specs[0].train_end + pd.Timedelta(days=8) < specs[0].val_start
    assert specs[0].val_end + pd.Timedelta(days=8) < specs[0].test_start
    with pytest.raises(ValueError, match="Need at least 102"):
        _build_folds(
            d_min,
            pd.Timestamp("2026-09-09"),
            folds=3,
            test_days=14,
            val_days=14,
            min_train_days=30,
            embargo_days=8,
        )

    db_path = tmp_path / "snapshot.duckdb"
    dates = [date(2026, 6, 1) + timedelta(days=i) for i in range(90)]
    _create_training_db(db_path, dates)
    clf, metadata = build_fixture_classifier(FIXTURE_CARDS)
    assert score_latest_snapshot(db_path, clf, metadata, min_price=100.0) == 0

    lift_returns = np.array([0.0, 5.0, 15.0, 25.0])
    lift_probs = np.array([0.1, 0.2, 0.8, 0.9])
    assert compute_lift_buckets(lift_returns, lift_probs, 12.0, 2) == [
        {
            "bucket": 1,
            "label": "Q1",
            "count": 2,
            "prob_min": 0.1,
            "prob_max": 0.2,
            "mean_return_pct": 2.5,
            "median_return_pct": 2.5,
            "spike_rate_pct": 0.0,
        },
        {
            "bucket": 2,
            "label": "Q2",
            "count": 2,
            "prob_min": 0.8,
            "prob_max": 0.9,
            "mean_return_pct": 20.0,
            "median_return_pct": 20.0,
            "spike_rate_pct": 100.0,
        },
    ]
