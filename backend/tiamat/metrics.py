"""Pure evaluation, ranking, calibration, thresholding, and fee-preset utilities."""

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve

from tiamat.config import (
    CALIBRATION_BIN_EDGES,
    DEFAULT_SPIKE_PROB_THRESHOLD,
    FEE_PRESETS,
    LIFT_BUCKETS,
    SPIKE_RETURN_PCT,
)

ENTRY_PRICE_TIERS = (
    ("$1-$5", 1.0, 5.0),
    ("$5-$20", 5.0, 20.0),
    ("$20+", 20.0, float("inf")),
)


def extract_feature_importances(model: Any, feature_cols: Sequence[str]) -> dict[str, float]:
    raw = np.asarray(getattr(model, "feature_importances_", []), dtype=float)
    if len(raw) != len(feature_cols):
        return {}
    raw = np.nan_to_num(raw, nan=0.0, posinf=0.0, neginf=0.0)
    total = float(raw.sum())
    norm = raw / total if total > 0.0 else np.zeros_like(raw)
    pairs = sorted(
        ((col, round(float(val), 4)) for col, val in zip(feature_cols, norm, strict=True)),
        key=lambda item: (-item[1], item[0]),
    )
    return dict(pairs)


def compute_lift_buckets(
    returns: pd.Series | np.ndarray,
    probs: np.ndarray,
    spike_return_pct: float = SPIKE_RETURN_PCT,
    n_buckets: int = LIFT_BUCKETS,
) -> list[dict[str, Any]]:
    if len(returns) == 0:
        return []
    frame = pd.DataFrame(
        {"ret": np.asarray(returns, dtype=float), "prob": np.asarray(probs, dtype=float)}
    )
    k = min(n_buckets, len(frame))
    # Ties break by input row order (method="first") to yield equal-sized buckets.
    ranks = frame["prob"].rank(method="first")
    frame["bucket"] = pd.qcut(ranks, q=k, labels=False, duplicates="drop")
    buckets: list[dict[str, Any]] = []
    for bucket_id, grp in frame.groupby("bucket", sort=True):
        buckets.append(
            {
                "bucket": int(bucket_id) + 1,
                "label": f"Q{int(bucket_id) + 1}",
                "count": int(len(grp)),
                "prob_min": round(float(grp["prob"].min()), 4),
                "prob_max": round(float(grp["prob"].max()), 4),
                "mean_return_pct": round(float(grp["ret"].mean()), 2),
                "median_return_pct": round(float(grp["ret"].median()), 2),
                "spike_rate_pct": round(float((grp["ret"] >= spike_return_pct).mean()) * 100.0, 2),
            }
        )
    return buckets


def compute_fbeta(
    precision: float | np.ndarray, recall: float | np.ndarray, beta: float
) -> float | np.ndarray:
    beta_sq = beta**2
    return (1.0 + beta_sq) * (precision * recall) / ((beta_sq * precision) + recall + 1e-8)


def compute_classification_metrics(
    y_true: pd.Series | np.ndarray,
    probs: np.ndarray,
    spike_return_pct: float,
    spike_prob_threshold: float,
    beta: float,
) -> dict[str, float | int]:
    y_bin = (np.asarray(y_true, dtype=float) >= spike_return_pct).astype(int)
    n_pos = int(y_bin.sum())
    base_rate_pct = (n_pos / max(1, len(y_bin))) * 100.0
    flagged = np.asarray(probs >= spike_prob_threshold, dtype=bool)
    n_pred = int(flagged.sum())
    tp = int(y_bin[flagged].sum())
    p_frac = tp / max(1, n_pred)
    r_frac = tp / max(1, n_pos)
    return {
        "flagged": n_pred,
        "precision_pct": p_frac * 100.0,
        "recall_pct": r_frac * 100.0,
        "base_rate_pct": base_rate_pct,
        "f_beta_score": float(compute_fbeta(p_frac, r_frac, beta)),
    }


def _top_k_precision(y_bin: np.ndarray, scores: np.ndarray, k: int) -> float:
    n = len(y_bin)
    if n == 0 or k <= 0:
        return 0.0
    k = min(k, n)
    y_arr = np.asarray(y_bin, dtype=float)
    s_arr = np.nan_to_num(np.asarray(scores, dtype=float), nan=-np.inf)
    cutoff = np.partition(s_arr, n - k)[n - k]
    above = s_arr > cutoff
    tied = s_arr == cutoff
    remaining = k - int(above.sum())
    hits = float(y_arr[above].sum())
    if remaining > 0:
        hits += remaining * (float(y_arr[tied].sum()) / int(tied.sum()))
    return (hits / k) * 100.0


def top_fraction_precision(y_bin: np.ndarray, scores: np.ndarray, frac: float) -> float:
    if len(y_bin) == 0:
        return 0.0
    return _top_k_precision(y_bin, scores, max(1, int(len(y_bin) * frac)))


def daily_top_k_precision(
    y_bin: np.ndarray, scores: np.ndarray, dates: pd.Series | np.ndarray, k: int = 100
) -> float:
    if len(y_bin) == 0:
        return 0.0
    tmp = pd.DataFrame({"d": np.asarray(dates), "y": y_bin, "s": scores})
    hits = [
        _top_k_precision(grp["y"].to_numpy(), grp["s"].to_numpy(), k)
        for _, grp in tmp.groupby("d", sort=True)
    ]
    return float(np.mean(hits)) if hits else 0.0


def compute_ranking_metrics(
    y_bin: np.ndarray, scores: np.ndarray, dates: pd.Series | np.ndarray
) -> dict[str, float]:
    pr_auc = (
        float(average_precision_score(y_bin, scores))
        if len(y_bin) > 0 and len(np.unique(y_bin)) > 1
        else 0.0
    )
    return {
        "pr_auc": round(pr_auc, 4),
        "top_20_pct": round(top_fraction_precision(y_bin, scores, 0.20), 2),
        "top_5_pct": round(top_fraction_precision(y_bin, scores, 0.05), 2),
        "top_2_pct": round(top_fraction_precision(y_bin, scores, 0.02), 2),
        "top_1_pct": round(top_fraction_precision(y_bin, scores, 0.01), 2),
        "top_100_per_day_pct": round(daily_top_k_precision(y_bin, scores, dates, 100), 2),
    }


def compute_calibration_bins(
    y_bin: np.ndarray,
    probs: np.ndarray,
    edges: Sequence[float] = CALIBRATION_BIN_EDGES,
) -> tuple[list[dict[str, Any]], float, float, float]:
    if len(y_bin) == 0:
        return [], 0.0, 0.0, 0.0
    clipped = np.clip(np.asarray(probs, dtype=float), 0.0, 1.0)
    y_arr = np.asarray(y_bin, dtype=int)
    brier = float(brier_score_loss(y_arr, clipped))
    base_rate = float(np.mean(y_arr))
    brier_base = base_rate * (1.0 - base_rate)
    bss = (1.0 - brier / brier_base) if brier_base > 0.0 else 0.0

    edge_list = list(edges)
    binned = pd.cut(clipped, bins=edge_list, include_lowest=True, right=True)
    frame = pd.DataFrame({"bin": binned, "p": clipped, "y": y_arr})
    bins: list[dict[str, Any]] = []
    ece_pct = 0.0
    total = len(y_arr)
    for interval, grp in frame.groupby("bin", observed=False):
        if len(grp) == 0:
            continue
        lo = float(interval.left)
        hi = float(interval.right)
        pred_pct = float(grp["p"].mean()) * 100.0
        actual_pct = float(grp["y"].mean()) * 100.0
        ece_pct += (len(grp) / total) * abs(pred_pct - actual_pct)
        bins.append(
            {
                "label": f"{int(round(max(0.0, lo) * 100))}-{int(round(hi * 100))}%",
                "min_prob": round(max(0.0, lo), 2),
                "max_prob": round(hi, 2),
                "count": int(len(grp)),
                "pred_pct": round(pred_pct, 2),
                "actual_pct": round(actual_pct, 2),
            }
        )
    return bins, round(brier, 5), round(bss, 4), round(ece_pct, 3)


def best_fbeta_threshold(
    y_true_bin: pd.Series | np.ndarray,
    probs: np.ndarray,
    beta: float,
    *,
    fallback: float = DEFAULT_SPIKE_PROB_THRESHOLD,
) -> float:
    y_bin = (np.asarray(y_true_bin) > 0).astype(int)
    p_all = np.asarray(probs, dtype=float)
    if int(y_bin.sum()) == 0:
        return fallback
    precisions, recalls, thresholds = precision_recall_curve(y_bin, p_all)
    if len(thresholds) == 0:
        return fallback
    f_scores = compute_fbeta(precisions[:-1], recalls[:-1], beta)
    return float(thresholds[int(np.argmax(f_scores))])


def summarize_fee_presets(
    entry_prices: np.ndarray, future_prices: np.ndarray
) -> list[dict[str, Any]]:
    if len(entry_prices) == 0:
        return [
            {
                "preset": name,
                "fee_pct": round(fee_rate * 100.0, 2),
                "flat_usd": round(flat_usd, 2),
                "mean_return_pct": 0.0,
                "win_rate_pct": 0.0,
            }
            for name, (fee_rate, flat_usd) in FEE_PRESETS.items()
        ]

    entry = np.asarray(entry_prices, dtype=float)
    exit_p = np.maximum(0.01, np.asarray(future_prices, dtype=float))
    results: list[dict[str, Any]] = []
    for name, (fee_rate, flat_usd) in FEE_PRESETS.items():
        net_proceeds = np.maximum(0.0, exit_p * (1.0 - fee_rate) - flat_usd)
        net_roi_pct = ((net_proceeds - entry) / entry) * 100.0
        results.append(
            {
                "preset": name,
                "fee_pct": round(fee_rate * 100.0, 2),
                "flat_usd": round(flat_usd, 2),
                "mean_return_pct": round(float(np.mean(net_roi_pct)), 2),
                "win_rate_pct": round(float(np.mean(net_roi_pct > 0.0)) * 100.0, 2),
            }
        )
    return results


def summarize_entry_price_tiers(
    entry_prices: np.ndarray, future_prices: np.ndarray
) -> list[dict[str, Any]]:
    entry = np.asarray(entry_prices, dtype=float)
    exit_p = np.asarray(future_prices, dtype=float)
    tiers: list[dict[str, Any]] = []
    for label, lo, hi in ENTRY_PRICE_TIERS:
        mask = (entry >= lo) & (entry < hi)
        tiers.append(
            {
                "tier": label,
                "count": int(mask.sum()),
                "fee_presets": summarize_fee_presets(entry[mask], exit_p[mask]),
            }
        )
    return tiers
