"""
src/api/forecast_service.py
---------------------------
Orchestrates feature-store lookup, sanitization, quantile prediction, Direct
unit economics, and Flipper defensive veto evaluation for /api/v1/forecast.
"""

import logging
from typing import Any, Sequence

import duckdb
import pandas as pd

from src.analytics.inference import (
    BuyerRadarProxyFlipperRule,
    ForecastBundle,
    evaluate_direct_flip_scalar,
    fill_feature_defaults,
    predict_quantiles,
)
from src.api.errors import AssetNotFoundError, FeatureStoreError, ServiceUnavailableError
from src.api.schemas import PredictionResponse
from src.config import FEATURE_COLS
from src.etl.schema import CONSENSUS_VENDOR

logger = logging.getLogger("uvicorn.error")

ALLOWED_FEATURE_COLS = tuple(FEATURE_COLS)


def normalize_finish(finish: str) -> str:
    lowered = finish.lower()
    return "normal" if lowered in ("nonfoil", "regular") else lowered


def sanitize_features_for_inference(feature_cols: list, feature_vals: tuple) -> pd.DataFrame:
    data = dict(zip(feature_cols, feature_vals, strict=True))
    return fill_feature_defaults(pd.DataFrame([data]), feature_cols)


def _fetch_latest_feature_row(
    db_conn: duckdb.DuckDBPyConnection,
    card_uuid: str,
    raw_finish: str,
    normalized_finish: str,
    feature_cols: Sequence[str],
) -> tuple[float, pd.DataFrame]:
    # Column names are filtered through ALLOWED_FEATURE_COLS before SQL interpolation.
    cols_sql = ", ".join(feature_cols)
    query = f"""
        SELECT current_price, vendor, {cols_sql} FROM fact_card_features
        WHERE uuid = ? AND finish = ? ORDER BY price_date DESC LIMIT 1
    """
    try:
        row = db_conn.cursor().execute(query, [card_uuid, normalized_finish]).fetchone()
    except Exception as exc:
        logger.error("Error reading feature store: %s", exc, exc_info=True)
        raise FeatureStoreError(f"Error reading feature store: {exc}") from exc

    if not row:
        raise AssetNotFoundError(f"Pricing metrics not found for finish '{raw_finish}'.")

    current_price = float(row[0]) if row[0] is not None else 0.0
    input_df = sanitize_features_for_inference(list(feature_cols), row[2:])
    return current_price, input_df


def _scalar(df: pd.DataFrame, col: str, default: float = 0.0) -> float:
    return float(df[col].iloc[0]) if col in df else default


def compute_card_forecast(
    card_uuid: str,
    finish: str,
    is_pro: bool,
    model_artifact: Any,
    db_conn: duckdb.DuckDBPyConnection,
) -> PredictionResponse:
    if not model_artifact:
        raise ServiceUnavailableError("Forecasting model artifact not loaded.")

    bundle = (
        model_artifact
        if isinstance(model_artifact, ForecastBundle)
        else ForecastBundle.from_artifact(model_artifact)
    )
    normalized_finish = normalize_finish(finish)
    feature_cols = [c for c in bundle.feature_cols if c in ALLOWED_FEATURE_COLS]
    current_price, input_df = _fetch_latest_feature_row(
        db_conn, card_uuid, finish, normalized_finish, feature_cols
    )

    preds = predict_quantiles(bundle, input_df)
    move_prob = float(preds.move_prob[0])
    predicted_gain_pct = float(preds.q50[0])
    cqr_lpb = float(preds.q10[0])
    model_mae_dollars = round(current_price * (bundle.mae_pct / 100.0), 4)

    decay_3d = _scalar(input_df, "price_decay_velocity_3d")
    amihud_val = _scalar(input_df, "amihud_illiquidity_30d")

    flip = evaluate_direct_flip_scalar(
        current_price=current_price,
        pred_return_pct=predicted_gain_pct,
        q10_return_pct=cqr_lpb,
        amihud=amihud_val,
        is_pro=is_pro,
    )
    rule = BuyerRadarProxyFlipperRule(prob_threshold=bundle.tau_buyer_radar)
    veto_reasons = rule.veto_reasons_scalar(
        move_prob=move_prob,
        cqr_lpb=cqr_lpb,
        decay_3d=decay_3d,
        net_expected_roi_pct=flip.exp_net_roi_pct,
        basis=flip.basis,
        allocated_units=flip.allocated_units,
    )

    return PredictionResponse(
        uuid=card_uuid,
        vendor=CONSENSUS_VENDOR,
        finish=normalized_finish,
        current_price=round(current_price, 2),
        # Exposes scalar-rounded exit price until Phase C aligns scalar/frame rounding.
        predicted_7d_price=flip.expected_exit_price,
        predicted_gain_pct=round(predicted_gain_pct, 2),
        model_mae=model_mae_dollars,
        move_prob=round(move_prob, 4),
        cqr_lpb=round(cqr_lpb, 2),
        price_decay_velocity_3d=round(decay_3d, 2),
        amihud_illiquidity_30d=round(amihud_val, 6),
        directional_accuracy_pct=None,
        expected_net_payout=round(flip.expected_payout, 2),
        net_expected_roi_pct=round(flip.exp_net_roi_pct, 2),
        is_dead_zone_clamped=flip.is_dead_zone_clamped,
        kappa_risk=round(flip.kappa_risk, 4),
        allocated_kelly_units=flip.allocated_units,
        is_defensive_vetoed=len(veto_reasons) > 0,
        veto_reasons=veto_reasons,
    )
