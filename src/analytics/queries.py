"""
src/analytics/queries.py
------------------------
Shared parameterized DuckDB read queries for training, backtesting, and scanners.
"""

from pathlib import Path
from typing import Sequence

import pandas as pd

from src.config import FEATURE_COLS, TRAINING_CONFIG
from src.etl.db import read_only_connection
from src.etl.schema import NO_SET_CODE
from src.pricing.fees import ck_credit_payout_sql, spatial_landed_basis_sql

LABELED_FEATURES_JOIN_SQL = """
    FROM fact_training_dataset t
    JOIN fact_card_features f
        ON t.uuid = f.uuid AND t.finish = f.finish AND t.price_date = f.price_date
    LEFT JOIN dim_cards d ON t.uuid = d.uuid
"""


def feature_select_sql(alias: str = "f", extra_cols: Sequence[str] = ()) -> str:
    """Comma-separated SQL projection list for model features plus optional store columns."""
    cols = (*FEATURE_COLS, *extra_cols)
    return ", ".join(f"{alias}.{col}" for col in cols)


def load_training_dataset_frame(db_path: Path) -> pd.DataFrame:
    """Load filtered training observations with features and forward return targets."""
    cfg = TRAINING_CONFIG
    target_col = cfg["TARGET_COL"]
    query = f"""
        SELECT
            t.price_date, t.current_price, t.{target_col},
            {feature_select_sql("f")}
        FROM fact_training_dataset t
        JOIN fact_card_features f
            ON t.uuid = f.uuid AND t.finish = f.finish AND t.price_date = f.price_date
        WHERE t.{target_col} IS NOT NULL
          AND t.current_price >= ?
          AND t.{target_col} BETWEEN ? AND ?
    """
    params = [
        float(cfg["MIN_PRICE_USD"]),
        float(cfg["MIN_RETURN_PCT"]),
        float(cfg["MAX_RETURN_PCT"]),
    ]
    with read_only_connection(db_path) as conn:
        return conn.execute(query, params).fetchdf()


def load_backtest_frame(db_path: Path, *, min_price: float) -> pd.DataFrame:
    """Load chronological labeled observations joined with card identity for backtesting."""
    query = f"""
        SELECT
            t.uuid, t.finish, t.price_date, t.current_price, t.target_return_7d_pct,
            {feature_select_sql("f")},
            COALESCE(d.name, t.uuid) AS name,
            COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code,
            d.collector_number
        {LABELED_FEATURES_JOIN_SQL}
        WHERE t.current_price >= ?
        ORDER BY t.price_date ASC
    """
    with read_only_connection(db_path) as conn:
        return conn.execute(query, [float(min_price)]).fetchdf()


def load_cpcv_buyer_frame(db_path: Path, *, min_price: float) -> pd.DataFrame:
    """Load labeled history with SMA-30 and microstructure regimes for buyer evaluation."""
    query = f"""
        SELECT
            t.uuid, t.finish, t.price_date, t.current_price, t.target_return_7d_pct,
            f.sma_30, f.microstructure_regime,
            {feature_select_sql("f")},
            COALESCE(d.name, t.uuid) AS name,
            COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code
        {LABELED_FEATURES_JOIN_SQL}
        WHERE t.current_price >= ?
          AND f.sma_30 IS NOT NULL AND f.sma_30 > 0
        ORDER BY t.price_date ASC
    """
    with read_only_connection(db_path) as conn:
        return conn.execute(query, [float(min_price)]).fetchdf()


def load_latest_market_features(
    db_path: Path,
    *,
    min_price: float,
    extra_feature_cols: Sequence[str] = (),
    extra_dim_cols: Sequence[str] = (),
    max_edhrec_rank: int = 0,
    reserved_only: bool = False,
    order_by_price_desc: bool = False,
) -> pd.DataFrame:
    """Load the latest feature snapshot per (uuid, finish)."""
    params: list[object] = [float(min_price)]
    filters: list[str] = []
    if reserved_only:
        filters.append("AND d.is_reserved = true")
    if max_edhrec_rank > 0:
        filters.append("AND (d.edhrec_rank IS NOT NULL AND d.edhrec_rank <= ?)")
        params.append(int(max_edhrec_rank))

    dim_extra_sql = "".join(f",\n                d.{col}" for col in extra_dim_cols)
    filter_sql = "\n              ".join(filters)
    order_clause = "ORDER BY current_price DESC" if order_by_price_desc else ""
    post_filter = (
        "WHERE sma_30 IS NOT NULL AND sma_30 > 0" if "sma_30" in extra_feature_cols else ""
    )

    query = f"""
        WITH latest_snapshot AS (
            SELECT
                f.uuid, f.finish, f.price_date, f.current_price,
                {feature_select_sql("f", extra_cols=extra_feature_cols)},
                COALESCE(d.name, f.uuid) AS name,
                COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code{dim_extra_sql}
            FROM fact_card_features f
            LEFT JOIN dim_cards d ON f.uuid = d.uuid
            WHERE f.current_price >= ?
              {filter_sql}
            QUALIFY ROW_NUMBER() OVER(PARTITION BY f.uuid, f.finish ORDER BY f.price_date DESC) = 1
        )
        SELECT * FROM latest_snapshot
        {post_filter}
        {order_clause}
    """
    with read_only_connection(db_path) as conn:
        return conn.execute(query, params).fetchdf()


def load_spatial_arbitrage(db_path: Path, *, min_spread: float, limit: int) -> pd.DataFrame:
    """Load top spatial TCGplayer-to-Card Kingdom store-credit spreads."""
    basis_sql = spatial_landed_basis_sql("f.tcg_price")
    payout_sql = ck_credit_payout_sql("f.ck_price")
    query = f"""
        SELECT
            f.uuid,
            COALESCE(d.name, f.uuid) AS name,
            COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code,
            f.finish,
            f.price_date,
            f.tcg_price,
            f.ck_price,
            {basis_sql} AS total_acquisition_basis,
            {payout_sql} AS ck_store_credit_payout,
            f.price_spread,
            f.spread_pct
        FROM fact_arbitrage_opportunities f
        LEFT JOIN dim_cards d ON f.uuid = d.uuid
        WHERE f.price_spread >= ?
        ORDER BY f.price_spread DESC
        LIMIT ?
    """
    with read_only_connection(db_path) as conn:
        return conn.execute(query, [float(min_spread), int(limit)]).fetchdf()
