"""
tiamat/features.py
-------------------------------
DuckDB OLAP feature engineering pipeline.
Builds the 10-feature store aligned to TCGplayer retail and Card Kingdom
buylist quotes, plus forward 7D training targets.
"""

import logging
import time
from pathlib import Path

import duckdb

from tiamat.config import (
    DB_PATH,
    DELTA_LOOKBACK_DAYS,
    DISPERSION_DAYS,
    LABEL_WINDOW_DAYS,
    QUOTE_MAX_STALENESS_DAYS,
    SHORT_LAG_OBS,
    SMA_LONG_DAYS,
    SMA_SHORT_DAYS,
)
from tiamat.db import write_connection

logger = logging.getLogger(__name__)


def build_feature_store(conn: duckdb.DuckDBPyConnection) -> int:
    """Populate `fact_card_features` with 10 explainable price, spread, and card features."""
    sma_short_preceding = SMA_SHORT_DAYS - 1
    dispersion_preceding = DISPERSION_DAYS - 1
    sma_long_preceding = SMA_LONG_DAYS - 1
    buylist_lookback = QUOTE_MAX_STALENESS_DAYS

    conn.execute("DROP TABLE IF EXISTS fact_card_features")
    conn.execute(f"""
        CREATE TABLE fact_card_features AS
        WITH daily_market AS (
            SELECT
                p.uuid,
                p.finish,
                p.price_date,
                MIN(
                    CASE WHEN p.vendor = 'tcgplayer' AND p.list_type = 'retail' THEN p.price END
                ) AS current_price,
                MAX(
                    CASE WHEN p.vendor = 'cardkingdom' AND p.list_type = 'buylist' THEN p.price END
                ) AS market_buylist,
                COUNT(DISTINCT CASE WHEN p.list_type = 'retail' THEN p.vendor END) AS active_vendors
            FROM fact_prices p
            LEFT JOIN dim_cards d ON p.uuid = d.uuid
            WHERE COALESCE(d.is_online_only, false) = false
            GROUP BY p.uuid, p.finish, p.price_date
            HAVING MIN(
                CASE WHEN p.vendor = 'tcgplayer' AND p.list_type = 'retail' THEN p.price END
            ) IS NOT NULL
        ),
        lagged AS (
            SELECT
                *,
                LAG(current_price, 1) OVER w_card AS price_t_minus_1,
                LAG(current_price, {SHORT_LAG_OBS}) OVER w_card AS price_t_minus_3,
                LAG(price_date, 1) OVER w_card AS date_t_minus_1,
                LAG(price_date, {SHORT_LAG_OBS}) OVER w_card AS date_t_minus_3
            FROM daily_market
            WINDOW w_card AS (PARTITION BY uuid, finish ORDER BY price_date ASC)
        ),
        returns AS (
            SELECT
                *,
                GREATEST(1.0, DATE_DIFF('day', date_t_minus_3, price_date)) AS dt_3d,
                ((current_price - price_t_minus_1) / NULLIF(price_t_minus_1, 0) * 100.0)
                / GREATEST(1, COALESCE(DATE_DIFF('day', date_t_minus_1, price_date), 1))
                AS raw_daily_return_pct
            FROM lagged
        ),
        rolling AS (
            SELECT
                *,
                COALESCE(
                    STDDEV(raw_daily_return_pct) OVER (
                        PARTITION BY uuid, finish ORDER BY price_date ASC
                        RANGE BETWEEN INTERVAL {dispersion_preceding} DAYS PRECEDING
                              AND CURRENT ROW
                    ),
                    0.0
                ) AS volatility_14d,
                AVG(current_price) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {sma_short_preceding} DAYS PRECEDING AND CURRENT ROW
                ) AS sma_7,
                AVG(current_price) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {sma_long_preceding} DAYS PRECEDING AND CURRENT ROW
                ) AS sma_30,
                LAST_VALUE(market_buylist IGNORE NULLS) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {buylist_lookback} DAYS PRECEDING AND CURRENT ROW
                ) AS filled_buylist
            FROM returns
        ),
        spreads AS (
            SELECT
                *,
                (current_price - filled_buylist) / NULLIF(current_price, 0) AS bid_ask_spread_ratio
            FROM rolling
        ),
        signals AS (
            SELECT
                *,
                ((current_price - sma_7) / NULLIF(sma_7, 0)) * 100.0 AS price_vs_sma7_pct,
                (sma_7 / NULLIF(sma_30, 0)) AS sma_ratio,
                -- Signed per-day slope over the last 3 observations (calendar-gap normalized).
                COALESCE(
                    ((current_price - price_t_minus_3) / NULLIF(price_t_minus_3, 0) / dt_3d)
                    * 100.0,
                    0.0
                ) AS slope_3obs_pct_per_day,
                (bid_ask_spread_ratio - FIRST_VALUE(bid_ask_spread_ratio IGNORE NULLS) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {DELTA_LOOKBACK_DAYS} DAYS PRECEDING AND CURRENT ROW
                )) AS spread_velocity_7d,
                (active_vendors - FIRST_VALUE(active_vendors) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {DELTA_LOOKBACK_DAYS} DAYS PRECEDING AND CURRENT ROW
                )) AS vendor_delta_7d
            FROM spreads
        ),
        card_metadata AS (
            SELECT
                uuid,
                CASE
                    WHEN LOWER(TRIM(rarity)) = 'mythic' THEN 4
                    WHEN LOWER(TRIM(rarity)) = 'rare' THEN 3
                    WHEN LOWER(TRIM(rarity)) = 'uncommon' THEN 2
                    WHEN LOWER(TRIM(rarity)) = 'common' THEN 1
                    ELSE 0
                END AS rarity_score
            FROM dim_cards
        )
        SELECT
            r.uuid,
            r.finish,
            r.price_date,
            r.current_price,
            r.sma_7,
            r.volatility_14d,
            r.price_vs_sma7_pct,
            COALESCE(r.raw_daily_return_pct, 0.0) AS daily_return_pct,
            r.slope_3obs_pct_per_day,
            r.sma_ratio,
            r.vendor_delta_7d,
            r.bid_ask_spread_ratio,
            r.spread_velocity_7d,
            CASE WHEN r.finish IN ('foil', 'etched') THEN 1 ELSE 0 END AS is_foil,
            COALESCE(m.rarity_score, 0) AS rarity_score
        FROM signals r
        LEFT JOIN card_metadata m ON r.uuid = m.uuid;
        """)
    return conn.execute("SELECT COUNT(*) FROM fact_card_features").fetchone()[0]


def build_training_dataset(conn: duckdb.DuckDBPyConnection) -> int:
    """Populate `fact_training_dataset` with forward target returns."""
    min_fwd_days, max_fwd_days = LABEL_WINDOW_DAYS
    conn.execute("DROP TABLE IF EXISTS fact_training_dataset")
    conn.execute(f"""
        CREATE TABLE fact_training_dataset AS
        WITH forward_targets AS (
            SELECT
                uuid,
                finish,
                price_date,
                current_price,
                FIRST_VALUE(current_price) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {min_fwd_days} DAYS FOLLOWING
                          AND INTERVAL {max_fwd_days} DAYS FOLLOWING
                ) AS future_price,
                FIRST_VALUE(price_date) OVER (
                    PARTITION BY uuid, finish ORDER BY price_date ASC
                    RANGE BETWEEN INTERVAL {min_fwd_days} DAYS FOLLOWING
                          AND INTERVAL {max_fwd_days} DAYS FOLLOWING
                ) AS target_date
            FROM fact_card_features
        )
        SELECT
            uuid,
            finish,
            price_date,
            target_date,
            current_price,
            future_price,
            (((future_price - current_price) / NULLIF(current_price, 0)) * 100.0)
                AS target_return_7d_pct
        FROM forward_targets
        WHERE future_price IS NOT NULL;
        """)
    return conn.execute("SELECT COUNT(*) FROM fact_training_dataset").fetchone()[0]


def run_feature_stages(conn: duckdb.DuckDBPyConnection) -> None:
    """Execute feature-store and training-dataset build stages."""
    prev_threads = int(conn.execute("SELECT current_setting('threads')").fetchone()[0])
    # Keep large ordered-window feature queries below the bounded build-memory limit.
    conn.execute("SET threads = 1")
    try:
        feature_rows = build_feature_store(conn)
        logger.info("fact_card_features populated: %s feature vectors", f"{feature_rows:,}")
        training_rows = build_training_dataset(conn)
        logger.info(
            "fact_training_dataset populated: %s labeled instances",
            f"{training_rows:,}",
        )
    finally:
        conn.execute(f"SET threads = {prev_threads}")


def build_analytical_features(db_path: Path = DB_PATH) -> None:
    if not db_path.exists():
        err_msg = f"Database not found at '{db_path}'. Run `python -m tiamat.load` first."
        logger.error(err_msg)
        raise FileNotFoundError(err_msg)

    logger.info("Building analytical features in %s", db_path)
    started = time.perf_counter()

    with write_connection(db_path) as conn:
        tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
        missing = {"fact_prices", "dim_cards"} - tables
        if missing:
            raise RuntimeError(
                f"Missing required ETL table(s): {', '.join(sorted(missing))}. "
                "Run `python -m tiamat.load` first."
            )

        run_feature_stages(conn)
        conn.execute("CHECKPOINT;")

    elapsed_s = time.perf_counter() - started
    logger.info("Feature engineering complete in %.2fs", elapsed_s)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    build_analytical_features(DB_PATH)
