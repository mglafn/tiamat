"""
src/config.py
-------------
Centralized Configuration and Single Source of Truth for Tiamat Quant Terminal.
Houses system paths, microstructural thresholds, model hyperparameters, and fee rate cards.
"""

import os
from pathlib import Path
from typing import NamedTuple, TypeVar, Union

_T = TypeVar("_T", int, float, str)


def _env(name: str, default: _T) -> _T:
    """Read an environment override coerced to `type(default)`."""
    raw = os.getenv(name)
    return default if raw is None else type(default)(raw)


# =====================================================================
# 1. CORE SYSTEM PATHS
# =====================================================================
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
MODELS_DIR = BASE_DIR / "models"

DB_PATH = DATA_DIR / "mtg_prices.duckdb"
PRUNE_TEMP_DB_PATH = DATA_DIR / "mtg_prices_unpruned_tmp.duckdb"
LEGACY_FULL_DB_PATH = DATA_DIR / "mtg_prices_full.duckdb"
MODEL_PATH = MODELS_DIR / "xgboost_forecast.joblib"

ALL_PRICES_XZ_PATH = RAW_DATA_DIR / "AllPrices.json.xz"
ALL_PRICES_JSON_PATH = RAW_DATA_DIR / "AllPrices.json"
CARDS_CSV_PATH = RAW_DATA_DIR / "cards.csv"


def ensure_data_dirs() -> None:
    """Create data, raw feed, and model directories when pipeline writers run."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)


def resolve_raw_prices_path(
    xz_path: Path = ALL_PRICES_XZ_PATH, json_path: Path = ALL_PRICES_JSON_PATH
) -> Path:
    """Return preferred raw prices feed (.xz archive first, then uncompressed .json)."""
    return xz_path if xz_path.exists() else json_path


# =====================================================================
# 2. FEATURE ENGINEERING & SCALE-INVARIANT MICROSTRUCTURE
# =====================================================================
MICROSTRUCTURE_CONFIG = {
    # Discrete minimum listing increment in USD (prevents zero-MAD denominator collapse)
    "MIN_TICK_USD": _env("MIN_TICK_USD", 0.01),
    # Statistical Z-score thresholds for Downside Z
    "KNIFE_Z_SCORE_THRESH": _env("KNIFE_Z_SCORE_THRESH", -1.96),
    "BOTTOM_Z_SCORE_THRESH": _env("BOTTOM_Z_SCORE_THRESH", -1.28),
    "NOISE_Z_SCORE_BOUND": _env("NOISE_Z_SCORE_BOUND", 1.00),
    # Exhaustion ratio cutoff (eta = a_t / (|v_t| + eps))
    "MIN_EXHAUSTION_RATIO": _env("MIN_EXHAUSTION_RATIO", 0.25),
}


FEATURE_WINDOW_CONFIG = {
    "SMA_SHORT_DAYS": 7,
    "DISPERSION_DAYS": 14,
    "SMA_LONG_DAYS": 30,
    "DELTA_LOOKBACK_DAYS": 7,
    "SHORT_LAG_OBS": 3,
    "PREV_LAG_OBS": 6,
    "EXHAUSTION_EPSILON": 1e-6,
    "MAD_TO_SIGMA": 1.4826,
}

HAMPEL_CONFIG = {
    "WINDOW_DAYS": 7,
    "MAD_TO_SIGMA": 1.4826,
    "IQR_TO_SIGMA": 0.7413,
    # PLACEHOLDER (HQ-04): 0.15 scale floor bounds downward glitch rejection
    "MEDIAN_SCALE_FLOOR_PCT": 0.15,
    "MIN_SCALE_USD": 0.25,
    "DOWNWARD_Z_THRESHOLD": 3.5,
    "SPIKE_MULT_THRESHOLD": 4.0,
    "SPIKE_REVERT_RATIO": 0.40,
}

ARBITRAGE_CONFIG = {
    "QUOTE_MAX_STALENESS_DAYS": 3,
    "DATA_FRESHNESS_MAX_DAYS": 3,
    "MIN_RAW_FEED_MB": 300.0,
}


# =====================================================================
# 3. DUAL-PERSONA PREDICTIVE ENGINE HYPERPARAMETERS
# =====================================================================
# Inclusive forward target horizon [7D, 14D]; embargo/purge must cover >= upper bound
LABEL_WINDOW_DAYS = (7, 14)

MODEL_CONFIG = {
    "QUANTILES": [0.10, 0.50, 0.90],
    # PLACEHOLDER: Unified right-tail spike target across training, scanning, and evaluation
    "SPIKE_THRESHOLD_PCT": _env("SPIKE_THRESHOLD_PCT", 12.0),
    "FLIPPER_FEE_HURDLE_PCT": _env("FLIPPER_FEE_HURDLE_PCT", 15.0),
    "Q10_FLOOR_PCT": _env("Q10_FLOOR_PCT", -15.0),
    "DECAY_VELOCITY_FLOOR_PCT": _env("DECAY_VELOCITY_FLOOR_PCT", -0.5),
    "DEFAULT_ROI_HURDLE_PCT": _env("DEFAULT_ROI_HURDLE_PCT", 8.0),
    "F_BETA_RECALL_WEIGHT": _env("F_BETA_RECALL_WEIGHT", 2.0),
    "EMBARGO_DAYS": max(LABEL_WINDOW_DAYS[1], _env("EMBARGO_DAYS", LABEL_WINDOW_DAYS[1])),
}

TRAINING_CONFIG = {
    "TARGET_COL": "target_return_7d_pct",
    "MIN_PRICE_USD": 1.00,
    "MIN_RETURN_PCT": -60.0,
    "MAX_RETURN_PCT": 200.0,
    "VAL_SPLIT_FRAC": 0.15,
    "TEST_SPLIT_FRAC": 0.15,
    "MIN_SPLIT_DAYS": 7,
    "TAU_CLAMP_MIN": 0.20,
    "TAU_CLAMP_MAX": 0.75,
    "DEFAULT_TAU_FALLBACK": 0.40,
    "DEFAULT_HOLDOUT_DAYS": 12,
    "XGB_PARAMS": {
        "n_estimators": 250,
        "learning_rate": 0.04,
        "max_depth": 5,
        "subsample": 0.85,
        "colsample_bytree": 0.80,
        "tree_method": "hist",
        "random_state": 42,
        "n_jobs": 4,
    },
}

CONDITION_CONFIG = {
    # PLACEHOLDER (HQ-03): Uniform scalar pending venue grading matrix
    "DIRECT_KAPPA": 0.985,
}


class FeatureSpec(NamedTuple):
    name: str
    dtype: type
    default: Union[float, int]


# Single source of truth for model features, inference types, and NaN defaults
FEATURE_SPECS = (
    FeatureSpec("sma_ratio", float, 1.0),
    FeatureSpec("volatility_14d", float, 0.0),
    FeatureSpec("daily_return_pct", float, 0.0),
    FeatureSpec("velocity_7d_pct", float, 0.0),
    FeatureSpec("bid_ask_spread_pct", float, 1.0),
    FeatureSpec("spread_velocity_7d", float, 0.0),
    FeatureSpec("vendor_delta_7d", float, 0.0),
    FeatureSpec("price_decay_velocity_3d", float, 0.0),
    FeatureSpec("amihud_illiquidity_30d", float, 0.0),
    FeatureSpec("z_downside_3d", float, 0.0),
    FeatureSpec("velocity_3d", float, 0.0),
    FeatureSpec("accel_3d", float, 0.0),
    FeatureSpec("exhaustion_ratio", float, 0.0),
    FeatureSpec("is_foil", int, 0),
    FeatureSpec("is_reserved", int, 0),
    FeatureSpec("mana_value", float, 0.0),
    FeatureSpec("popularity_score", float, 0.0),
    FeatureSpec("is_land", int, 0),
    FeatureSpec("is_creature", int, 0),
    FeatureSpec("asset_age_years", float, 0.0),
    FeatureSpec("rarity_score", int, 1),
)

FEATURE_COLS = [spec.name for spec in FEATURE_SPECS]
FEATURE_SCHEMA = {spec.name: (spec.dtype, spec.default) for spec in FEATURE_SPECS}

# PLACEHOLDER (HQ-02): Fixed capital/unit caps pending real volume/depth liquidity policy
SIZING_CONFIG = {
    "PORTFOLIO_EQUITY_USD": _env("PORTFOLIO_EQUITY_USD", 10000.0),
    "MAX_POSITION_DOLLARS": _env("MAX_POSITION_DOLLARS", 50.0),
    "MAX_UNITS_PER_ASSET": _env("MAX_UNITS_PER_ASSET", 4),
}


# =====================================================================
# 4. BUYER STRATEGY & CPCV SCORECARD TOLERANCES
# =====================================================================
EVAL_CONFIG = {
    "CPCV_N_GROUPS": _env("CPCV_N_GROUPS", 5),
    "CPCV_K_TEST": _env("CPCV_K_TEST", 1),
    "PURGE_HORIZON_DAYS": _env("PURGE_HORIZON_DAYS", MODEL_CONFIG["EMBARGO_DAYS"]),
    "SUPPORT_CUSHION_PCT": _env("SUPPORT_CUSHION_PCT", -2.5),
    "DRAWDOWN_TOLERANCE_PCT": _env("DRAWDOWN_TOLERANCE_PCT", -5.0),
}


# =====================================================================
# 5. MARKETPLACE RATE CARDS & PHYSICAL FRICTIONS (see SOURCES_OF_TRUTH.md)
# =====================================================================
FEE_CONFIG = {
    # Tier 1 — External platform policy (TCGplayer & Card Kingdom rate cards)
    "STANDARD_COMMISSION": 0.1075,
    "DIRECT_COMMISSION": 0.0895,
    "PRO_FEE": 0.025,
    "COMMISSION_CAP_USD": 75.00,
    "PROCESSING_RATE": 0.025,
    "PROCESSING_FIXED_USD": 0.30,
    "DIRECT_FIXED_USD": 1.12,
    "DIRECT_FLOOR_USD": 0.40,
    "DIRECT_TIER1_MAX_USD": 2.49,
    "DIRECT_TIER1_RATE": 0.50,
    "STORE_CREDIT_MULTIPLIER": 1.30,
    # Tier 2 — Derived fee-cliff boundaries (verified against derive_dead_zone_max at 7.5% tax)
    "DIRECT_DEAD_ZONE_MIN": 2.50,
    "DIRECT_DEAD_ZONE_MAX": 2.67,
    "DIRECT_DEAD_ZONE_MAX_PRO": 2.75,
    # Tier 3 — Internal operational shipping, freight & tax proxies
    "INBOUND_POSTAGE_LOW_USD": 0.99,
    "INBOUND_POSTAGE_HIGH_USD": 0.15,
    "INBOUND_POSTAGE_THRESHOLD_USD": 5.00,
    "HUB_FREIGHT_USD": 0.012,
    "OUTBOUND_BATCH_FREIGHT_USD": 0.09,
    "DEFAULT_TAX_RATE": 0.075,
}
