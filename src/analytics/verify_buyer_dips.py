"""
src/analytics/verify_buyer_dips.py
-----------------------------------
Holdout & Microstructure Regime Evaluator for Generalist Buyers.
PLACEHOLDER (HQ-08): Evaluates static holdout predictions and SQL regime slices
(does not retrain quantile models across CPCV folds).
"""

import itertools
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from src.analytics.inference import (
    fill_feature_defaults,
    predict_buyer_breakout,
    try_load_forecast_bundle,
)
from src.analytics.queries import load_cpcv_buyer_frame
from src.cli.console import print_msg
from src.cli.reports import render_cpcv_scorecard
from src.config import DB_PATH, EVAL_CONFIG, MODEL_CONFIG, MODEL_PATH, TRAINING_CONFIG


@dataclass
class SignalTally:
    """Accumulator for empirical trigger count, hit count, and realized forward returns."""

    entries: int = 0
    hits: int = 0
    returns: list[float] = field(default_factory=list)

    def add(self, frame: pd.DataFrame, hit_mask: pd.Series) -> None:
        self.entries += len(frame)
        self.hits += int(hit_mask.sum())
        self.returns.extend(frame["target_return_7d_pct"].tolist())

    @property
    def accuracy_pct(self) -> float:
        if self.entries == 0:
            return 0.0
        return (self.hits / self.entries) * 100.0

    @property
    def avg_return_pct(self) -> float:
        return float(np.mean(self.returns)) if self.returns else 0.0


class PurgedGroupTimeSeriesSplitter:
    """
    Combinatorial Purged Cross-Validation (CPCV) Splitter with Purging & Embargo.
    Generates train/test integer index positions with zero target overlap.
    """

    def __init__(
        self,
        n_groups: int = EVAL_CONFIG["CPCV_N_GROUPS"],
        k_test_groups: int = EVAL_CONFIG["CPCV_K_TEST"],
        purge_horizon: int = EVAL_CONFIG["PURGE_HORIZON_DAYS"],
        embargo_pct: float = 0.02,
    ):
        self.n_groups = n_groups
        self.k_test_groups = k_test_groups
        self.purge_horizon = purge_horizon
        self.embargo_pct = embargo_pct

    def split(self, df: pd.DataFrame, date_column: str = "price_date"):
        dates = pd.to_datetime(df[date_column]).sort_values().unique()
        total_dates = len(dates)
        embargo_length = max(self.purge_horizon, int(np.floor(self.embargo_pct * total_dates)))

        group_bounds = np.array_split(dates, self.n_groups)
        group_indices = list(range(self.n_groups))
        test_combinations = list(itertools.combinations(group_indices, self.k_test_groups))

        for test_groups in test_combinations:
            test_dates_set = set()
            for group_idx in test_groups:
                test_dates_set.update(group_bounds[group_idx])

            test_dates = sorted(test_dates_set)
            test_start, test_end = test_dates[0], test_dates[-1]

            purge_start = test_start - pd.Timedelta(days=self.purge_horizon)
            embargo_end = test_end + pd.Timedelta(days=embargo_length)

            train_mask = (df[date_column] < purge_start) | (df[date_column] > embargo_end)
            test_mask = df[date_column].isin(test_dates)

            yield np.where(train_mask)[0], np.where(test_mask)[0]


def run_cpcv_buyer_verification(
    db_path: Path = DB_PATH, model_path: Path = MODEL_PATH
) -> Optional[dict[str, float | int]]:
    if not db_path.exists():
        print_msg(f"[bold red]Error:[/bold red] Database not found at {db_path}", err=True)
        return None

    try:
        df = load_cpcv_buyer_frame(db_path, min_price=TRAINING_CONFIG["MIN_PRICE_USD"])
    except Exception as exc:
        print_msg(f"\n[bold red][Database Query Error]:[/bold red] {exc}")
        print_msg(
            "Please ensure `python -m src.analytics.build_features` has finished executing.\n"
        )
        return None

    if len(df) == 0:
        print_msg("[yellow]No records available for backtesting.[/yellow]", err=True)
        return None

    df["price_date"] = pd.to_datetime(df["price_date"])
    cfg = EVAL_CONFIG

    bundle = try_load_forecast_bundle(model_path)
    buyer_radar_available = bundle is not None and bundle.has_buyer_radar
    oos_cutoff = pd.to_datetime(bundle.split_date) if (bundle and bundle.split_date) else None

    splitter = PurgedGroupTimeSeriesSplitter(
        n_groups=cfg["CPCV_N_GROUPS"],
        k_test_groups=cfg["CPCV_K_TEST"],
        purge_horizon=cfg["PURGE_HORIZON_DAYS"],
    )

    floor_tally = SignalTally()
    knife_tally = SignalTally()
    radar_tally = SignalTally()
    seen_dates = set()

    for _, test_idx in splitter.split(df, "price_date"):
        test_df = df.iloc[test_idx].copy()
        if len(test_df) == 0:
            continue

        # Deduplicate dates across combinations when CPCV_K_TEST > 1
        test_df = test_df[~test_df["price_date"].isin(seen_dates)]
        if len(test_df) == 0:
            continue
        seen_dates.update(test_df["price_date"].unique())

        floors = test_df[test_df["microstructure_regime"] == "CONFIRMED_LOCAL_BOTTOM"]
        floor_tally.add(floors, floors["target_return_7d_pct"] >= cfg["SUPPORT_CUSHION_PCT"])

        knives = test_df[test_df["microstructure_regime"] == "FALLING_KNIFE"]
        knife_tally.add(knives, knives["target_return_7d_pct"] < 0.0)

        # Buyer Radar Pre-Spike Breakout (strictly OOS >= split_date to avoid leakage)
        if buyer_radar_available and bundle is not None:
            oos_df = (
                test_df[test_df["price_date"] >= oos_cutoff] if oos_cutoff is not None else test_df
            )
            if len(oos_df) > 0:
                X_test_sub = fill_feature_defaults(oos_df, bundle.feature_cols)
                calibrated_p, _ = predict_buyer_breakout(bundle, X_test_sub)
                spike_alerts = oos_df[calibrated_p >= bundle.tau_buyer_radar]
                radar_tally.add(
                    spike_alerts,
                    spike_alerts["target_return_7d_pct"] >= MODEL_CONFIG["SPIKE_THRESHOLD_PCT"],
                )

    floor_df_all = df[df["microstructure_regime"] == "CONFIRMED_LOCAL_BOTTOM"]
    buyer_alpha = (
        float(
            (
                (floor_df_all["sma_30"] - floor_df_all["current_price"]) / floor_df_all["sma_30"]
            ).mean()
            * 100.0
        )
        if len(floor_df_all) > 0
        else 0.0
    )
    drawdown_avoidance_rate_pct = (
        float((np.array(floor_tally.returns) > cfg["DRAWDOWN_TOLERANCE_PCT"]).mean() * 100.0)
        if floor_tally.returns
        else 0.0
    )
    floor_integrity_rate_pct = (
        float((np.array(floor_tally.returns) >= cfg["SUPPORT_CUSHION_PCT"]).mean() * 100.0)
        if floor_tally.returns
        else 0.0
    )

    metrics = {
        "total_instances": len(df),
        "total_floor_entries": floor_tally.entries,
        "floor_acc": floor_tally.accuracy_pct,
        "floor_avg": floor_tally.avg_return_pct,
        "total_knife_vetoes": knife_tally.entries,
        "knife_acc": knife_tally.accuracy_pct,
        "knife_avg": knife_tally.avg_return_pct,
        "total_radar_alerts": radar_tally.entries,
        "radar_acc": radar_tally.accuracy_pct,
        "radar_avg": radar_tally.avg_return_pct,
        "buyer_alpha": buyer_alpha,
        "dar": drawdown_avoidance_rate_pct,
        "fir": floor_integrity_rate_pct,
    }
    render_cpcv_scorecard(**metrics, cfg=cfg)
    return metrics


if __name__ == "__main__":
    run_cpcv_buyer_verification(DB_PATH, MODEL_PATH)
