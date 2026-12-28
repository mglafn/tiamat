"""
backend/tiamat/model.py
-----------------------
Single-model XGBoost spike classifier: embargoed evaluation against volatility
baselines, calibration and fee-preset summaries, full-data refit for serving,
and atomic DuckDB forecast snapshot writes.
"""

import json
import logging
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb

from tiamat.config import (
    DB_PATH,
    DEFAULT_SPIKE_PROB_THRESHOLD,
    EMBARGO_DAYS,
    F_BETA_WEIGHT,
    FEATURE_COLS,
    FEATURE_SCHEMA,
    LIFT_BUCKETS,
    MIN_PRICE_USD,
    MIN_SPLIT_DAYS,
    SPIKE_RETURN_PCT,
    TARGET_COL,
    TEST_SPLIT_FRAC,
    VAL_SPLIT_FRAC,
    XGB_PARAMS,
)
from tiamat.db import read_only_connection, write_connection
from tiamat.metrics import (
    best_fbeta_threshold,
    compute_calibration_bins,
    compute_classification_metrics,
    compute_lift_buckets,
    compute_ranking_metrics,
    extract_feature_importances,
    summarize_entry_price_tiers,
    summarize_fee_presets,
)

logger = logging.getLogger(__name__)

METADATA_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ModelMetadata:
    schema_version: int = METADATA_SCHEMA_VERSION
    trained_at: str = ""
    spike_return_pct: float = SPIKE_RETURN_PCT
    spike_prob_threshold: float = DEFAULT_SPIKE_PROB_THRESHOLD
    f_beta_weight: float = F_BETA_WEIGHT
    train_date_range: list[str] = field(default_factory=list)
    val_date_range: list[str] = field(default_factory=list)
    test_date_range: list[str] = field(default_factory=list)
    serving_train_date_range: list[str] = field(default_factory=list)
    train_rows: int = 0
    val_rows: int = 0
    test_rows: int = 0
    serving_train_rows: int = 0
    spike_base_rate_pct: float = 0.0
    spike_precision_pct: float = 0.0
    spike_recall_pct: float = 0.0
    f_beta_score: float = 0.0
    flagged_count: int = 0
    brier_score: float = 0.0
    brier_skill_score: float = 0.0
    ece_pct: float = 0.0
    metrics: dict[str, float] = field(default_factory=dict)
    baselines: dict[str, dict[str, float]] = field(default_factory=dict)
    feature_importances: dict[str, float] = field(default_factory=dict)
    lift_buckets: list[dict[str, Any]] = field(default_factory=list)
    calibration_bins: list[dict[str, Any]] = field(default_factory=list)
    fee_presets: list[dict[str, Any]] = field(default_factory=list)
    entry_price_tiers: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class TemporalSplit:
    X_train: pd.DataFrame
    y_train: pd.Series
    X_val: pd.DataFrame
    y_val: pd.Series
    X_test: pd.DataFrame
    y_test: pd.Series
    test_dates: np.ndarray
    test_current_price: np.ndarray
    test_future_price: np.ndarray
    train_date_range: list[str]
    val_date_range: list[str]
    test_date_range: list[str]


def fill_feature_defaults(df: pd.DataFrame, feature_cols: Sequence[str]) -> pd.DataFrame:
    """Coerce feature columns to configured dtypes, preserving NaN where configured."""
    out = df[list(feature_cols)].copy()
    for col in feature_cols:
        series = pd.to_numeric(out[col], errors="coerce")
        if col in FEATURE_SCHEMA:
            target_type, default_val = FEATURE_SCHEMA[col]
            if target_type is int:
                out[col] = series.fillna(default_val).astype(int)
            elif math.isfinite(float(default_val)):
                out[col] = series.fillna(default_val).astype(float)
            else:
                out[col] = series.astype(float)
        else:
            out[col] = series.astype(float)
    return out


def fit_classifier(
    X_train: pd.DataFrame,
    y_train_bin: pd.Series | np.ndarray,
    *,
    params: Mapping[str, Any] | None = None,
) -> xgb.XGBClassifier:
    """Fit the shared XGBoost binary spike classifier."""
    clf = xgb.XGBClassifier(objective="binary:logistic", **(dict(params or XGB_PARAMS)))
    clf.fit(X_train, y_train_bin, verbose=False)
    return clf


def _predict_probs(model: Any, X: pd.DataFrame) -> np.ndarray:
    if len(X) == 0:
        return np.empty(0, dtype=float)
    return np.nan_to_num(np.asarray(model.predict_proba(X)[:, 1], dtype=float), nan=0.0)


def _date_range(dates: pd.Series) -> list[str]:
    if len(dates) == 0:
        return ["", ""]
    return [str(dates.min().date()), str(dates.max().date())]


def load_training_dataset_frame(db_path: Path) -> pd.DataFrame:
    cols_sql = ", ".join(f"f.{col}" for col in FEATURE_COLS)
    query = f"""
        SELECT t.price_date, t.current_price, t.future_price, t.{TARGET_COL}, {cols_sql}
        FROM fact_training_dataset t
        JOIN fact_card_features f
            ON t.uuid = f.uuid AND t.finish = f.finish AND t.price_date = f.price_date
        WHERE t.{TARGET_COL} IS NOT NULL
          AND t.current_price >= ?
        ORDER BY t.price_date, t.uuid, t.finish
    """
    with read_only_connection(db_path) as conn:
        return conn.execute(query, [float(MIN_PRICE_USD)]).fetchdf()


def split_by_time(df: pd.DataFrame, embargo_days: int = EMBARGO_DAYS) -> TemporalSplit:
    if len(df) == 0:
        raise ValueError("No training observations matched filters in fact_training_dataset.")

    dates = pd.to_datetime(df["price_date"])
    order = dates.argsort(kind="stable").to_numpy()
    dates = dates.iloc[order].reset_index(drop=True)
    ordered = df.iloc[order].reset_index(drop=True)

    min_span_days = 2 * (embargo_days + 1) + 2 * MIN_SPLIT_DAYS
    min_inclusive_days = min_span_days + 1
    total_days = (dates.max() - dates.min()).days
    if total_days < min_span_days:
        raise ValueError(
            f"Insufficient temporal span ({total_days}d); at least {min_inclusive_days} "
            f"inclusive labeled days are required for the 2x{embargo_days}d embargo split."
        )
    test_days = max(MIN_SPLIT_DAYS, int(total_days * TEST_SPLIT_FRAC))
    val_days = max(MIN_SPLIT_DAYS, int(total_days * VAL_SPLIT_FRAC))
    embargo_delta = pd.Timedelta(days=embargo_days + 1)

    test_start_date = dates.max() - pd.Timedelta(days=test_days - 1)
    val_end_date = test_start_date - embargo_delta
    val_start_date = val_end_date - pd.Timedelta(days=val_days - 1)
    train_cutoff_date = val_start_date - embargo_delta

    X = fill_feature_defaults(ordered, FEATURE_COLS)
    y = ordered[TARGET_COL].astype(float)

    train_mask = dates <= train_cutoff_date
    val_mask = (dates >= val_start_date) & (dates <= val_end_date)
    test_mask = dates >= test_start_date

    split = TemporalSplit(
        X_train=X.loc[train_mask],
        y_train=y.loc[train_mask],
        X_val=X.loc[val_mask],
        y_val=y.loc[val_mask],
        X_test=X.loc[test_mask],
        y_test=y.loc[test_mask],
        test_dates=dates.loc[test_mask].to_numpy(),
        test_current_price=ordered.loc[test_mask, "current_price"].to_numpy(dtype=float),
        test_future_price=ordered.loc[test_mask, "future_price"].to_numpy(dtype=float),
        train_date_range=_date_range(dates.loc[train_mask]),
        val_date_range=_date_range(dates.loc[val_mask]),
        test_date_range=_date_range(dates.loc[test_mask]),
    )
    if len(split.X_train) == 0 or len(split.X_val) == 0 or len(split.X_test) == 0:
        raise ValueError(
            f"Insufficient temporal span ({total_days}d) for 2x{embargo_days}d embargoes "
            f"(Train={len(split.X_train)}, Val={len(split.X_val)}, Test={len(split.X_test)}). "
            f"Provide at least {min_inclusive_days} inclusive labeled days "
            f"for the 2x{embargo_days}d embargo split."
        )
    return split


def _write_forecasts_and_metadata(
    conn: duckdb.DuckDBPyConnection,
    out: pd.DataFrame,
    metadata: ModelMetadata,
) -> None:
    payload = json.dumps(asdict(metadata))
    conn.execute("BEGIN TRANSACTION")
    try:
        conn.execute("DROP TABLE IF EXISTS fact_forecasts")
        conn.execute("""
            CREATE TABLE fact_forecasts (
                uuid VARCHAR,
                finish price_finish,
                price_date DATE,
                current_price DOUBLE,
                spike_prob DOUBLE
            )
            """)
        if len(out) > 0:
            conn.register("forecasts_df", out)
            try:
                conn.execute("""
                    INSERT INTO fact_forecasts
                    SELECT
                        uuid,
                        CAST(finish AS price_finish),
                        CAST(price_date AS DATE),
                        current_price,
                        spike_prob
                    FROM forecasts_df
                    """)
            finally:
                conn.unregister("forecasts_df")
        conn.execute("DROP TABLE IF EXISTS dim_model_metadata")
        conn.execute("CREATE TABLE dim_model_metadata (payload_json VARCHAR)")
        conn.execute("INSERT INTO dim_model_metadata VALUES (?)", [payload])
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def score_latest_snapshot(
    db_path: Path,
    classifier: Any,
    metadata: ModelMetadata,
    *,
    feature_cols: Sequence[str] = FEATURE_COLS,
    min_price: float = MIN_PRICE_USD,
) -> int:
    """Score the latest row per (uuid, finish) into `fact_forecasts` + `dim_model_metadata`."""
    cols = list(feature_cols)
    cols_sql = ", ".join(cols)
    query = f"""
        WITH latest AS (
            SELECT uuid, finish, price_date, current_price, {cols_sql}
            FROM fact_card_features
            QUALIFY ROW_NUMBER() OVER (PARTITION BY uuid, finish ORDER BY price_date DESC) = 1
        )
        SELECT uuid, finish, price_date, current_price, {cols_sql}
        FROM latest
        WHERE current_price >= ?
    """
    with read_only_connection(db_path) as conn:
        df = conn.execute(query, [float(min_price)]).fetchdf()

    if len(df) == 0:
        out = pd.DataFrame()
    else:
        X = fill_feature_defaults(df, cols)
        out = pd.DataFrame(
            {
                "uuid": df["uuid"].astype(str),
                "finish": df["finish"].astype(str),
                "price_date": pd.to_datetime(df["price_date"]).dt.date,
                "current_price": df["current_price"].astype(float),
                "spike_prob": _predict_probs(classifier, X),
            }
        )

    with write_connection(db_path) as conn:
        _write_forecasts_and_metadata(conn, out, metadata)
        conn.execute("CHECKPOINT;")
    return len(out)


def train_and_score(db_path: Path = DB_PATH) -> ModelMetadata:
    """Evaluate split model vs. baselines, refit on all labeled rows, and score latest snapshot."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found at '{db_path}'. Run ETL first.")

    started = time.perf_counter()
    logger.info("Loading training observations from %s", db_path)
    df = load_training_dataset_frame(db_path)
    split = split_by_time(df, EMBARGO_DAYS)
    logger.info(
        "Split ready: train=%s (%s..%s), val=%s (%s..%s), test=%s (%s..%s), embargo=%dd",
        f"{len(split.X_train):,}",
        split.train_date_range[0],
        split.train_date_range[1],
        f"{len(split.X_val):,}",
        split.val_date_range[0],
        split.val_date_range[1],
        f"{len(split.X_test):,}",
        split.test_date_range[0],
        split.test_date_range[1],
        EMBARGO_DAYS,
    )

    y_train_bin = (split.y_train >= SPIKE_RETURN_PCT).astype(int)
    if y_train_bin.nunique() < 2:
        raise ValueError(
            "Training split requires both spike and non-spike observations "
            f"for threshold >= {SPIKE_RETURN_PCT:.1f}%."
        )

    logger.info("Training evaluation spike classifier for P(return >= %.1f%%)", SPIKE_RETURN_PCT)
    eval_clf = fit_classifier(split.X_train, y_train_bin)
    val_probs = _predict_probs(eval_clf, split.X_val)
    y_val_bin = (split.y_val >= SPIKE_RETURN_PCT).astype(int).to_numpy()
    tau = best_fbeta_threshold(y_val_bin, val_probs, beta=F_BETA_WEIGHT)

    y_test = split.y_test.to_numpy(dtype=float)
    y_test_bin = (y_test >= SPIKE_RETURN_PCT).astype(int)
    test_probs = _predict_probs(eval_clf, split.X_test)
    ranking = compute_ranking_metrics(y_test_bin, test_probs, split.test_dates)
    clf_metrics = compute_classification_metrics(
        y_test, test_probs, SPIKE_RETURN_PCT, tau, F_BETA_WEIGHT
    )
    lift_buckets = compute_lift_buckets(y_test, test_probs, SPIKE_RETURN_PCT, LIFT_BUCKETS)
    cal_bins, brier, bss, ece_pct = compute_calibration_bins(y_test_bin, test_probs)
    importances = extract_feature_importances(eval_clf, FEATURE_COLS)

    # Fair baselines evaluated on the exact same holdout split.
    raw_vol_scores = np.nan_to_num(split.X_test["volatility_14d"].to_numpy(dtype=float), nan=0.0)
    vol_clf = fit_classifier(split.X_train[["volatility_14d"]], y_train_bin)
    vol_probs = _predict_probs(vol_clf, split.X_test[["volatility_14d"]])
    baselines = {
        "raw_vol_14d": compute_ranking_metrics(y_test_bin, raw_vol_scores, split.test_dates),
        "xgb_vol_only": compute_ranking_metrics(y_test_bin, vol_probs, split.test_dates),
    }

    flagged_mask = test_probs >= tau
    fee_presets = summarize_fee_presets(
        split.test_current_price[flagged_mask], split.test_future_price[flagged_mask]
    )
    entry_price_tiers = summarize_entry_price_tiers(
        split.test_current_price[flagged_mask], split.test_future_price[flagged_mask]
    )

    marketplace = next((p for p in fee_presets if p["preset"] == "marketplace"), None)
    logger.info(
        "Split holdout (tau=%.3f, n=%s, base=%.2f%%): PR-AUC=%.4f "
        "(vol_only=%.4f, raw_vol=%.4f) | top2%%=%.2f%% top100/d=%.2f%% "
        "(vol_only=%.2f%%) | P=%.1f%% R=%.1f%% F%.1f=%.3f | Brier=%.5f BSS=%.3f ECE=%.3fpp "
        "| mkt_mean=%+.2f%%",
        tau,
        f"{len(y_test):,}",
        clf_metrics["base_rate_pct"],
        ranking["pr_auc"],
        baselines["xgb_vol_only"]["pr_auc"],
        baselines["raw_vol_14d"]["pr_auc"],
        ranking["top_2_pct"],
        ranking["top_100_per_day_pct"],
        baselines["xgb_vol_only"]["top_100_per_day_pct"],
        clf_metrics["precision_pct"],
        clf_metrics["recall_pct"],
        F_BETA_WEIGHT,
        clf_metrics["f_beta_score"],
        brier,
        bss,
        ece_pct,
        marketplace["mean_return_pct"] if marketplace else 0.0,
    )

    train_date_range = split.train_date_range
    val_date_range = split.val_date_range
    test_date_range = split.test_date_range
    train_rows = len(split.X_train)
    val_rows = len(split.X_val)
    test_rows = len(split.X_test)
    del split, eval_clf, vol_clf, val_probs, test_probs, vol_probs, raw_vol_scores, flagged_mask

    # Refit serving model on all labeled rows so live scores are not stale.
    all_dates = pd.to_datetime(df["price_date"])
    X_all = fill_feature_defaults(df, FEATURE_COLS)
    y_all_bin = (df[TARGET_COL].astype(float) >= SPIKE_RETURN_PCT).astype(int)
    serving_range = _date_range(all_dates)
    logger.info(
        "Refitting serving classifier on %s labeled rows (%s..%s)",
        f"{len(X_all):,}",
        serving_range[0],
        serving_range[1],
    )
    serving_clf = fit_classifier(X_all, y_all_bin)

    metadata = ModelMetadata(
        trained_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        spike_prob_threshold=round(float(tau), 4),
        train_date_range=train_date_range,
        val_date_range=val_date_range,
        test_date_range=test_date_range,
        serving_train_date_range=serving_range,
        train_rows=train_rows,
        val_rows=val_rows,
        test_rows=test_rows,
        serving_train_rows=len(X_all),
        spike_base_rate_pct=round(float(clf_metrics["base_rate_pct"]), 2),
        spike_precision_pct=round(float(clf_metrics["precision_pct"]), 1),
        spike_recall_pct=round(float(clf_metrics["recall_pct"]), 1),
        f_beta_score=round(float(clf_metrics["f_beta_score"]), 3),
        flagged_count=int(clf_metrics["flagged"]),
        brier_score=brier,
        brier_skill_score=bss,
        ece_pct=ece_pct,
        metrics=ranking,
        baselines=baselines,
        feature_importances=importances,
        lift_buckets=lift_buckets,
        calibration_bins=cal_bins,
        fee_presets=fee_presets,
        entry_price_tiers=entry_price_tiers,
    )
    snapshot_rows = score_latest_snapshot(db_path, serving_clf, metadata)
    logger.info(
        "Scored %s latest rows into fact_forecasts (%.1fs)",
        f"{snapshot_rows:,}",
        time.perf_counter() - started,
    )
    return metadata


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    train_and_score(DB_PATH)
