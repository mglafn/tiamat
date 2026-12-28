"""
backend/tiamat/config.py
------------------------
Centralized configuration for Tiamat Forecast: paths, DuckDB ENUM schema,
10-feature store schema, model hyperparameters, and illustrative fee presets.
"""

import os
from pathlib import Path
from typing import NamedTuple

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"

DB_PATH = Path(os.getenv("TIAMAT_DB_PATH") or str(DATA_DIR / "mtg_prices.duckdb"))

ALL_PRICES_XZ_PATH = RAW_DATA_DIR / "AllPrices.json.xz"
CARDS_CSV_PATH = RAW_DATA_DIR / "cards.csv"


def ensure_data_dirs(*dirs: Path) -> None:
    """Create target directories when pipeline writers run."""
    for directory in dirs:
        directory.mkdir(parents=True, exist_ok=True)


# cardsphere and starcitygames are accepted if present, though recent feeds
# only include tcgplayer, cardkingdom, and manapool.
PRICE_VENDORS = (
    "tcgplayer",
    "cardkingdom",
    "cardsphere",
    "starcitygames",
    "manapool",
)
LIST_TYPES = ("retail", "buylist")
FINISHES = ("normal", "foil", "etched")
UNKNOWN_CARD_NAME = "Unknown Card"
NO_SET_CODE = "UNK"


def _sql_values(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


PRICE_ENUM_DDL = f"""
    CREATE OR REPLACE TYPE price_vendor AS ENUM ({_sql_values(PRICE_VENDORS)});
    CREATE OR REPLACE TYPE price_list_type AS ENUM ({_sql_values(LIST_TYPES)});
    CREATE OR REPLACE TYPE price_finish AS ENUM ({_sql_values(FINISHES)});
"""

QUOTE_MAX_STALENESS_DAYS = 3
# Illustrative fee presets (excludes tax, shipping, and per-item $75 commission cap).
# Marketplace Level 1-4 (effective 2026-02-10): 10.75% commission + 2.5% + $0.30 processing.
# Format: (proportional_fee_rate, flat_fee_usd)
FEE_PRESETS: dict[str, tuple[float, float]] = {
    "gross": (0.0, 0.0),
    "marketplace": (0.1325, 0.30),
}

# Rolling feature windows (names match SQL column names in features.py).
SMA_SHORT_DAYS = 7
DISPERSION_DAYS = 14
# 30d window warms up fully once rolling history exceeds 90d via _merge_prior_history.
SMA_LONG_DAYS = 30
DELTA_LOOKBACK_DAYS = 7
SHORT_LAG_OBS = 3

# Trailing Hampel + 1-day look-ahead spike-revert filter (pricing series only).
ANOMALY_WINDOW_DAYS = 7
ANOMALY_MAD_TO_SIGMA = 1.4826
ANOMALY_IQR_TO_SIGMA = 0.7413
ANOMALY_MEDIAN_SCALE_FLOOR_PCT = 0.15
ANOMALY_MIN_SCALE_USD = 0.25
ANOMALY_DOWNWARD_Z_THRESHOLD = 3.5
ANOMALY_SPIKE_MULT_THRESHOLD = 4.0
ANOMALY_SPIKE_REVERT_RATIO = 0.40
ANOMALY_FORWARD_FILL_MAX_DAYS = 14

# Inclusive forward target horizon [7D, 8D]; embargo must cover >= upper bound.
LABEL_WINDOW_DAYS = (7, 8)
EMBARGO_DAYS = LABEL_WINDOW_DAYS[1]

SPIKE_RETURN_PCT = 12.0
F_BETA_WEIGHT = 0.5
LIFT_BUCKETS = 5
CALIBRATION_BIN_EDGES = (0.0, 0.05, 0.10, 0.20, 0.30, 0.50, 1.0)

TARGET_COL = "target_return_7d_pct"
MIN_PRICE_USD = 1.00
VAL_SPLIT_FRAC = 0.15
TEST_SPLIT_FRAC = 0.15
MIN_SPLIT_DAYS = 7
DEFAULT_SPIKE_PROB_THRESHOLD = 0.20

XGB_PARAMS: dict[str, int | float | str] = {
    "n_estimators": 250,
    "learning_rate": 0.04,
    "max_depth": 5,
    "subsample": 0.85,
    "colsample_bytree": 0.80,
    "tree_method": "hist",
    "random_state": 42,
    "n_jobs": 4,
}


class FeatureSpec(NamedTuple):
    name: str
    dtype: type
    default: float | int


_NAN = float("nan")

FEATURE_SPECS = (
    FeatureSpec("volatility_14d", float, 0.0),
    FeatureSpec("price_vs_sma7_pct", float, 0.0),
    FeatureSpec("daily_return_pct", float, 0.0),
    FeatureSpec("slope_3obs_pct_per_day", float, 0.0),
    FeatureSpec("sma_ratio", float, 1.0),
    FeatureSpec("vendor_delta_7d", float, 0.0),
    FeatureSpec("bid_ask_spread_ratio", float, _NAN),
    FeatureSpec("spread_velocity_7d", float, _NAN),
    FeatureSpec("is_foil", int, 0),
    FeatureSpec("rarity_score", int, 0),
)

FEATURE_COLS = [spec.name for spec in FEATURE_SPECS]
FEATURE_SCHEMA = {spec.name: (spec.dtype, spec.default) for spec in FEATURE_SPECS}
