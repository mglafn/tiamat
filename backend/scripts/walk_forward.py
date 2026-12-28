"""
backend/scripts/walk_forward.py
-------------------------------
Standalone offline expanding-window walk-forward evaluation for the spike classifier.
Reuses embargo rules, hyperparameters, ranking metrics, and calibration from `tiamat`.
"""

import argparse
import logging
import sys
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from tiamat.config import (
    DB_PATH,
    EMBARGO_DAYS,
    F_BETA_WEIGHT,
    FEATURE_COLS,
    SPIKE_RETURN_PCT,
    TARGET_COL,
)
from tiamat.metrics import (
    best_fbeta_threshold,
    compute_calibration_bins,
    compute_classification_metrics,
    compute_ranking_metrics,
)
from tiamat.model import fill_feature_defaults, fit_classifier, load_training_dataset_frame

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FoldSpec:
    index: int
    train_end: pd.Timestamp
    val_start: pd.Timestamp
    val_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


def _build_folds(
    d_min: pd.Timestamp,
    d_max: pd.Timestamp,
    *,
    folds: int,
    test_days: int,
    val_days: int,
    min_train_days: int,
    embargo_days: int,
) -> list[FoldSpec]:
    available_days = (d_max - d_min).days + 1
    required_days = min_train_days + 2 * embargo_days + val_days + folds * test_days
    if available_days < required_days:
        raise ValueError(
            f"Need at least {required_days} inclusive labeled days for {folds}x{test_days}d "
            f"folds ({val_days}d val, 2x{embargo_days}d embargo, {min_train_days}d min train); "
            f"found {available_days}d ({d_min.date()}..{d_max.date()})."
        )

    embargo_delta = pd.Timedelta(days=embargo_days + 1)
    specs: list[FoldSpec] = []
    for k in range(folds):
        offset = (folds - 1 - k) * test_days
        test_end = d_max - pd.Timedelta(days=offset)
        test_start = test_end - pd.Timedelta(days=test_days - 1)
        val_end = test_start - embargo_delta
        val_start = val_end - pd.Timedelta(days=val_days - 1)
        train_end = val_start - embargo_delta
        specs.append(FoldSpec(k + 1, train_end, val_start, val_end, test_start, test_end))
    return specs


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline expanding walk-forward evaluation")
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--test-days", type=int, default=14)
    parser.add_argument("--val-days", type=int, default=14)
    parser.add_argument("--min-train-days", type=int, default=30)
    args = parser.parse_args()

    if min(args.folds, args.test_days, args.val_days, args.min_train_days) < 1:
        parser.error("All window arguments must be positive integers.")

    df = load_training_dataset_frame(DB_PATH)
    if len(df) == 0:
        logger.error("No training rows found in %s.", DB_PATH)
        sys.exit(1)

    dates = pd.to_datetime(df["price_date"])
    d_min, d_max = dates.min(), dates.max()
    try:
        specs = _build_folds(
            d_min,
            d_max,
            folds=args.folds,
            test_days=args.test_days,
            val_days=args.val_days,
            min_train_days=args.min_train_days,
            embargo_days=EMBARGO_DAYS,
        )
    except ValueError as exc:
        logger.error("%s", exc)
        sys.exit(1)

    X_all = fill_feature_defaults(df, FEATURE_COLS)
    y_all = df[TARGET_COL].astype(float)

    print(
        f"Walk-forward: {len(specs)} folds x {args.test_days}d test "
        f"({args.val_days}d val, 2x{EMBARGO_DAYS}d embargo) across {d_min.date()}..{d_max.date()}"
    )
    print(
        f"{'fold':4s} {'test_window':23s} {'tr_d':>4s} {'PR-AUC':>6s} {'volPR':>6s} "
        f"{'top2%':>6s} {'top100':>6s} {'Brier':>7s} {'tau':>5s} {'P/R/F':>16s} {'sec':>5s}"
    )

    rows: list[dict[str, float]] = []
    for spec in specs:
        t0 = time.perf_counter()
        train_mask = dates <= spec.train_end
        val_mask = (dates >= spec.val_start) & (dates <= spec.val_end)
        test_mask = (dates >= spec.test_start) & (dates <= spec.test_end)

        X_tr, y_tr = X_all.loc[train_mask], y_all.loc[train_mask]
        X_val, y_val = X_all.loc[val_mask], y_all.loc[val_mask].to_numpy(dtype=float)
        X_te, y_te = X_all.loc[test_mask], y_all.loc[test_mask].to_numpy(dtype=float)
        test_dates = dates.loc[test_mask].to_numpy()
        if len(X_tr) == 0 or len(X_val) == 0 or len(X_te) == 0:
            raise RuntimeError(f"Fold {spec.index} has an empty split.")

        y_tr_bin = (y_tr >= SPIKE_RETURN_PCT).astype(int)
        if y_tr_bin.nunique() < 2:
            raise RuntimeError(f"Fold {spec.index} training split lacks both classes.")

        clf = fit_classifier(X_tr, y_tr_bin)
        vol_clf = fit_classifier(X_tr[["volatility_14d"]], y_tr_bin)

        val_probs = np.nan_to_num(np.asarray(clf.predict_proba(X_val)[:, 1], dtype=float), nan=0.0)
        test_probs = np.nan_to_num(np.asarray(clf.predict_proba(X_te)[:, 1], dtype=float), nan=0.0)
        vol_probs = np.nan_to_num(
            np.asarray(vol_clf.predict_proba(X_te[["volatility_14d"]])[:, 1], dtype=float),
            nan=0.0,
        )

        y_val_bin = (y_val >= SPIKE_RETURN_PCT).astype(int)
        y_te_bin = (y_te >= SPIKE_RETURN_PCT).astype(int)
        tau = best_fbeta_threshold(y_val_bin, val_probs, beta=F_BETA_WEIGHT)
        rank = compute_ranking_metrics(y_te_bin, test_probs, test_dates)
        vol_rank = compute_ranking_metrics(y_te_bin, vol_probs, test_dates)
        _, brier, _, _ = compute_calibration_bins(y_te_bin, test_probs)
        m = compute_classification_metrics(y_te, test_probs, SPIKE_RETURN_PCT, tau, F_BETA_WEIGHT)

        elapsed = time.perf_counter() - t0
        tr_days = (spec.train_end - d_min).days + 1
        win_lbl = f"{spec.test_start.date()}..{spec.test_end.date()}"
        prf_str = f"{m['precision_pct']:4.1f}/{m['recall_pct']:4.1f}/{m['f_beta_score']:.3f}"
        print(
            f"F{spec.index:<3d} {win_lbl:23s} {tr_days:4d} {rank['pr_auc']:6.3f} "
            f"{vol_rank['pr_auc']:6.3f} {rank['top_2_pct']:5.2f}% {rank['top_100_per_day_pct']:5.2f}% "
            f"{brier:7.5f} {tau:5.3f} {prf_str:>16s} {elapsed:4.1f}s"
        )
        rows.append(
            {
                "pr_auc": rank["pr_auc"],
                "vol_pr_auc": vol_rank["pr_auc"],
                "top_2_pct": rank["top_2_pct"],
                "top_100": rank["top_100_per_day_pct"],
                "brier": brier,
                "tau": tau,
                "f_beta": float(m["f_beta_score"]),
            }
        )

    summary = pd.DataFrame(rows)
    print(
        f"Mean ({len(rows)} folds): PR-AUC={summary['pr_auc'].mean():.3f} "
        f"(vol={summary['vol_pr_auc'].mean():.3f}) | "
        f"top2%={summary['top_2_pct'].mean():.2f}% top100/d={summary['top_100'].mean():.2f}% | "
        f"Brier={summary['brier'].mean():.5f} | "
        f"tau={summary['tau'].mean():.3f} F={summary['f_beta'].mean():.3f}"
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    main()
