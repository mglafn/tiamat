"""
src/analytics/inference.py
--------------------------
Shared model bundle loading, feature sanitization, multi-quantile prediction,
and Direct flip economics across API, market scan, and backtest.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

import joblib
import numpy as np
import pandas as pd

from src.analytics.condition import DEFAULT_CONDITION_POLICY, ConditionPolicy
from src.analytics.flipper_rules import (
    BuyerRadarProxyFlipperRule,
    FlipperEntryRule,
    FlipperGates,
)
from src.analytics.sizing import FixedCapSizingPolicy, SizingPolicy
from src.config import (
    FEATURE_COLS,
    FEATURE_SCHEMA,
    FEE_CONFIG,
    MODEL_CONFIG,
    MODEL_PATH,
    TRAINING_CONFIG,
)
from src.pricing.fees import (
    calculate_direct_payout_series,
    landed_basis_series,
)

logger = logging.getLogger(__name__)

__all__ = [
    "BuyerRadarProxyFlipperRule",
    "DirectFlipScalar",
    "FlipperEntryRule",
    "FlipperGates",
    "ForecastBundle",
    "QuantilePredictions",
    "evaluate_direct_flip_frame",
    "evaluate_direct_flip_scalar",
    "fill_feature_defaults",
    "load_forecast_bundle",
    "predict_buyer_breakout",
    "predict_quantiles",
    "score_candidates",
    "try_load_forecast_bundle",
]


@dataclass(frozen=True)
class ForecastBundle:
    """Loaded quantile regressors, spike calibrator, and artifact metadata."""

    quantile_models: dict[float, Any]
    isotonic_calibrator: Any
    feature_cols: tuple[str, ...]
    tau_buyer_radar: float
    mae_pct: float
    split_date: Optional[str]

    @classmethod
    def from_artifact(cls, artifact: dict[str, Any]) -> "ForecastBundle":
        metrics = artifact.get("metrics") or {}
        tau_raw = metrics.get("tau_buyer_radar")
        if tau_raw is None:
            tau_raw = metrics.get("prob_threshold")
        if tau_raw is None:
            tau_raw = artifact.get("optimal_tau_buyer", TRAINING_CONFIG["DEFAULT_TAU_FALLBACK"])

        feature_cols = tuple(artifact.get("feature_cols") or FEATURE_COLS)
        return cls(
            quantile_models=dict(artifact.get("quantile_models") or {}),
            isotonic_calibrator=artifact.get("isotonic_calibrator"),
            feature_cols=feature_cols,
            tau_buyer_radar=float(tau_raw),
            mae_pct=float(metrics.get("mae_pct", 0.0)),
            split_date=metrics.get("split_date"),
        )

    def to_artifact(
        self, *, tau_flipper_hurdle: float = MODEL_CONFIG["FLIPPER_FEE_HURDLE_PCT"]
    ) -> dict[str, Any]:
        """Serialize bundle into the current artifact schema."""
        return {
            "quantile_models": dict(self.quantile_models),
            "isotonic_calibrator": self.isotonic_calibrator,
            "optimal_tau_buyer": float(self.tau_buyer_radar),
            "regressor": self.quantile_models.get(0.50),
            "feature_cols": list(self.feature_cols),
            "metrics": {
                "mae_pct": float(self.mae_pct),
                "prob_threshold": float(self.tau_buyer_radar),
                "tau_flipper_hurdle": float(tau_flipper_hurdle),
                "tau_buyer_radar": float(self.tau_buyer_radar),
                "split_date": self.split_date,
            },
        }

    @property
    def has_full_quantiles(self) -> bool:
        return self.isotonic_calibrator is not None and all(
            q in self.quantile_models for q in (0.10, 0.50, 0.90)
        )

    @property
    def has_buyer_radar(self) -> bool:
        return self.isotonic_calibrator is not None and 0.90 in self.quantile_models


@dataclass(frozen=True)
class QuantilePredictions:
    """Monotonic quantile return predictions and calibrated spike probabilities."""

    q10: np.ndarray
    q50: np.ndarray
    q90: np.ndarray
    move_prob: np.ndarray


@dataclass(frozen=True)
class DirectFlipScalar:
    """Unit economics for a single Direct flip forecast."""

    basis: float
    expected_exit_price: float
    expected_payout: float
    expected_net_profit: float
    exp_net_roi_pct: float
    kappa_risk: float
    allocated_units: int
    is_dead_zone_clamped: bool


def load_forecast_bundle(model_path: Path = MODEL_PATH) -> ForecastBundle:
    artifact = joblib.load(model_path)
    return ForecastBundle.from_artifact(artifact)


def try_load_forecast_bundle(model_path: Path = MODEL_PATH) -> Optional[ForecastBundle]:
    if not model_path.exists():
        return None
    try:
        return load_forecast_bundle(model_path)
    except Exception as exc:
        logger.warning("Failed to load model bundle from %s: %s", model_path, exc)
        return None


def fill_feature_defaults(df: pd.DataFrame, feature_cols: Sequence[str]) -> pd.DataFrame:
    """Select and coerce model features using canonical FEATURE_SCHEMA defaults."""
    out = df[list(feature_cols)].copy()
    for col in feature_cols:
        if col in FEATURE_SCHEMA:
            target_type, default_val = FEATURE_SCHEMA[col]
            out[col] = (
                pd.to_numeric(out[col], errors="coerce").fillna(default_val).astype(target_type)
            )
        else:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0).astype(float)
    return out


def _predict_array(model: Any, X: pd.DataFrame) -> np.ndarray:
    return np.nan_to_num(np.asarray(model.predict(X), dtype=float), nan=0.0)


def predict_quantiles(bundle: Optional[ForecastBundle], X: pd.DataFrame) -> QuantilePredictions:
    n_rows = len(X)
    if n_rows == 0 or bundle is None or not bundle.has_full_quantiles:
        return QuantilePredictions(
            q10=np.full(n_rows, MODEL_CONFIG["Q10_FLOOR_PCT"], dtype=float),
            q50=np.zeros(n_rows, dtype=float),
            q90=np.zeros(n_rows, dtype=float),
            move_prob=np.zeros(n_rows, dtype=float),
        )

    q_models = bundle.quantile_models
    q50 = _predict_array(q_models[0.50], X)
    q90 = np.maximum(_predict_array(q_models[0.90], X), q50)
    q10 = np.minimum(_predict_array(q_models[0.10], X), q50)
    move_prob = np.nan_to_num(
        np.asarray(bundle.isotonic_calibrator.transform(q90), dtype=float), nan=0.0
    )
    return QuantilePredictions(q10=q10, q50=q50, q90=q90, move_prob=move_prob)


def predict_buyer_breakout(
    bundle: Optional[ForecastBundle], X: pd.DataFrame
) -> tuple[np.ndarray, np.ndarray]:
    n_rows = len(X)
    if n_rows == 0 or bundle is None or not bundle.has_buyer_radar:
        return np.zeros(n_rows, dtype=float), np.zeros(n_rows, dtype=float)

    q_models = bundle.quantile_models
    q90 = _predict_array(q_models[0.90], X)
    if 0.50 in q_models:
        q90 = np.maximum(q90, _predict_array(q_models[0.50], X))
    move_prob = np.nan_to_num(
        np.asarray(bundle.isotonic_calibrator.transform(q90), dtype=float), nan=0.0
    )
    return move_prob, q90


def score_candidates(bundle: Optional[ForecastBundle], df: pd.DataFrame) -> pd.DataFrame:
    """Attach `move_prob`, `pred_magnitude`, and `cqr_lpb` predictions onto a candidate DataFrame."""
    out = df.copy()
    if len(out) == 0:
        out["move_prob"] = pd.Series(dtype=float)
        out["pred_magnitude"] = pd.Series(dtype=float)
        out["cqr_lpb"] = pd.Series(dtype=float)
        return out

    feature_cols = bundle.feature_cols if bundle is not None else FEATURE_COLS
    X = fill_feature_defaults(out, feature_cols)
    preds = predict_quantiles(bundle, X)
    out["move_prob"] = preds.move_prob
    out["pred_magnitude"] = preds.q50
    out["cqr_lpb"] = preds.q10
    return out


def _evaluate_direct_flip_core(
    df: pd.DataFrame,
    *,
    is_pro: bool,
    tax_rate: float,
    condition_policy: ConditionPolicy,
    sizing_policy: Optional[SizingPolicy],
    round_exit_to_cents: bool,
) -> tuple[pd.DataFrame, pd.Series]:
    out = df.copy()
    out["basis"] = landed_basis_series(out["current_price"], tax_rate=tax_rate, channel="direct")
    raw_exit = out["current_price"] * (1.0 + out["pred_magnitude"] / 100.0)
    if round_exit_to_cents:
        raw_exit = pd.Series([round(float(v), 2) for v in raw_exit], index=out.index)
    out["exp_exit"] = np.maximum(0.01, raw_exit)

    raw_payout = calculate_direct_payout_series(
        out["exp_exit"], tax_rate=tax_rate, clamp_dead_zone=True, is_pro=is_pro
    )
    kappa_risk = condition_policy.evaluate(out["exp_exit"])
    out["exp_exit_payout"] = raw_payout * kappa_risk
    out["exp_net_profit"] = out["exp_exit_payout"] - out["basis"]
    out["exp_net_roi_pct"] = (out["exp_net_profit"] / out["basis"]) * 100.0

    allocator = sizing_policy or FixedCapSizingPolicy()
    amihud_col = out["amihud_illiquidity_30d"] if "amihud_illiquidity_30d" in out else None
    out["allocated_units"] = allocator.allocate(
        expected_roi_pct=out["exp_net_roi_pct"],
        lower_bound_return_pct=out["cqr_lpb"],
        basis=out["basis"],
        amihud=amihud_col,
    )
    return out, kappa_risk


def evaluate_direct_flip_scalar(
    current_price: float,
    pred_return_pct: float,
    q10_return_pct: float,
    amihud: float = 0.0,
    is_pro: bool = False,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    condition_policy: ConditionPolicy = DEFAULT_CONDITION_POLICY,
    sizing_policy: Optional[SizingPolicy] = None,
) -> DirectFlipScalar:
    row_df = pd.DataFrame(
        [
            {
                "current_price": float(current_price),
                "pred_magnitude": float(pred_return_pct),
                "cqr_lpb": float(q10_return_pct),
                "amihud_illiquidity_30d": float(amihud),
            }
        ]
    )
    # Scalar path rounds expected exit to cents prior to Phase C unification
    evaluated, kappa_series = _evaluate_direct_flip_core(
        row_df,
        is_pro=is_pro,
        tax_rate=tax_rate,
        condition_policy=condition_policy,
        sizing_policy=sizing_policy,
        round_exit_to_cents=True,
    )
    row = evaluated.iloc[0]
    expected_exit_price = float(row["exp_exit"])
    dead_zone_max = (
        FEE_CONFIG["DIRECT_DEAD_ZONE_MAX_PRO"] if is_pro else FEE_CONFIG["DIRECT_DEAD_ZONE_MAX"]
    )
    is_clamped = FEE_CONFIG["DIRECT_DEAD_ZONE_MIN"] <= expected_exit_price <= dead_zone_max
    return DirectFlipScalar(
        basis=float(row["basis"]),
        expected_exit_price=expected_exit_price,
        expected_payout=float(row["exp_exit_payout"]),
        expected_net_profit=float(row["exp_net_profit"]),
        exp_net_roi_pct=float(row["exp_net_roi_pct"]),
        kappa_risk=float(kappa_series.iloc[0]),
        allocated_units=int(row["allocated_units"]),
        is_dead_zone_clamped=is_clamped,
    )


def evaluate_direct_flip_frame(
    df: pd.DataFrame,
    is_pro: bool = False,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    condition_policy: ConditionPolicy = DEFAULT_CONDITION_POLICY,
    sizing_policy: Optional[SizingPolicy] = None,
) -> pd.DataFrame:
    evaluated, _ = _evaluate_direct_flip_core(
        df,
        is_pro=is_pro,
        tax_rate=tax_rate,
        condition_policy=condition_policy,
        sizing_policy=sizing_policy,
        round_exit_to_cents=False,
    )
    return evaluated
