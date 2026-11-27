"""Catalog search, printings resolution, price history, and card summary routes."""

import logging
from typing import List, Optional

import duckdb
from fastapi import APIRouter, Depends, Query

from src.analytics.results import money
from src.api.deps import get_db
from src.api.errors import ApiError, AssetNotFoundError, FeatureStoreError
from src.api.forecast_service import normalize_finish
from src.api.schemas import (
    CardMarketSummary,
    CardSearchResult,
    CardVariant,
    CatalogCard,
    PriceHistoryPoint,
)
from src.etl.db import fetch_dicts, fetch_one_dict
from src.etl.schema import CONSENSUS_VENDOR, NO_SET_CODE, NON_USD_VENDORS_SQL, UNKNOWN_CARD_NAME

logger = logging.getLogger("uvicorn.error")
router = APIRouter()


@router.get("/api/v1/catalog", response_model=List[CatalogCard], tags=["Catalog"])
def get_catalog(db_conn: duckdb.DuckDBPyConnection = Depends(get_db)):
    query = (
        "SELECT uuid, name, set_code, collector_number "
        "FROM dim_cards WHERE is_online_only = false"
    )
    try:
        rows = fetch_dicts(db_conn, query)
    except Exception as exc:
        raise FeatureStoreError(f"Failed to query dim_cards: {exc}") from exc

    return [
        CatalogCard(
            uuid=row["uuid"],
            name=row["name"],
            set_code=row["set_code"],
            collector_number=str(row["collector_number"]) if row["collector_number"] else None,
        )
        for row in rows
    ]


@router.get(
    "/api/v1/card/printings/{card_uuid}", response_model=List[CardVariant], tags=["Catalog"]
)
def get_card_printings(card_uuid: str, db_conn: duckdb.DuckDBPyConnection = Depends(get_db)):
    query = f"""
        WITH target_card AS (
            SELECT name FROM dim_cards WHERE uuid = ?
        ),
        latest_prices AS (
            SELECT uuid, price AS floor_price
            FROM fact_prices
            WHERE format = 'paper' AND list_type = 'retail'
              AND vendor NOT IN ({NON_USD_VENDORS_SQL})
            QUALIFY ROW_NUMBER() OVER (PARTITION BY uuid ORDER BY price_date DESC, price ASC) = 1
        )
        SELECT
            d.uuid, d.set_code, d.collector_number, p.floor_price, d.edhrec_rank
        FROM dim_cards d
        LEFT JOIN latest_prices p ON d.uuid = p.uuid
        WHERE d.name = (SELECT name FROM target_card) AND d.is_online_only = false
        ORDER BY (d.uuid = ?) DESC, d.set_code ASC, d.collector_number ASC
        LIMIT 40
    """
    try:
        rows = fetch_dicts(db_conn, query, [card_uuid, card_uuid])
    except Exception as exc:
        raise FeatureStoreError(f"Failed to resolve variants: {exc}") from exc

    return [
        CardVariant(
            uuid=row["uuid"],
            set_code=row["set_code"],
            collector_number=str(row["collector_number"]) if row["collector_number"] else None,
            floor_price=money(row["floor_price"]),
            edhrec_rank=int(row["edhrec_rank"]) if row["edhrec_rank"] is not None else None,
        )
        for row in rows
    ]


@router.get(
    "/api/v1/card/history/{card_uuid}", response_model=List[PriceHistoryPoint], tags=["Analytics"]
)
def get_card_history(
    card_uuid: str,
    finish: str = Query("normal"),
    days: int = Query(60),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    normalized_finish = normalize_finish(finish)
    query = """
        SELECT
            CAST(price_date AS VARCHAR) AS price_date,
            current_price, sma_7, sma_30, daily_return_pct
        FROM fact_card_features
        WHERE uuid = ? AND finish = ?
        ORDER BY price_date DESC LIMIT ?
    """
    try:
        rows = fetch_dicts(db_conn, query, [card_uuid, normalized_finish, days])
    except Exception as exc:
        raise FeatureStoreError(f"Failed to fetch price history: {exc}") from exc

    rows.reverse()
    return [
        PriceHistoryPoint(
            price_date=row["price_date"],
            price=money(row["current_price"]) or 0.0,
            sma_7=money(row["sma_7"]),
            sma_30=money(row["sma_30"]),
            daily_return_pct=money(row["daily_return_pct"]),
        )
        for row in rows
    ]


@router.get("/api/v1/search", response_model=List[CardSearchResult], tags=["Search"])
def search_card_by_name(
    name: str = Query(..., min_length=2),
    limit: int = Query(20, le=100),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    query = f"""
        WITH latest_prices AS (
            SELECT uuid, finish, vendor, price
            FROM fact_prices
            WHERE list_type = 'retail' AND format = 'paper'
              AND vendor NOT IN ({NON_USD_VENDORS_SQL})
            QUALIFY ROW_NUMBER() OVER(
                PARTITION BY uuid, finish, vendor ORDER BY price_date DESC
            ) = 1
        )
        SELECT
            d.uuid, d.name, d.set_code, d.collector_number, p.finish,
            MIN(p.price) AS floor_price,
            AVG(p.price) AS avg_price,
            COUNT(DISTINCT p.vendor) AS vendor_count
        FROM dim_cards d
        JOIN latest_prices p ON d.uuid = p.uuid
        WHERE d.name ILIKE ? AND d.is_online_only = false
        GROUP BY d.uuid, d.name, d.set_code, d.collector_number, p.finish
        ORDER BY floor_price DESC
        LIMIT ?
    """
    try:
        rows = fetch_dicts(db_conn, query, [f"%{name}%", limit])
    except Exception as exc:
        raise FeatureStoreError(f"Search query execution failed: {exc}") from exc

    return [
        CardSearchResult(
            uuid=row["uuid"],
            name=row["name"],
            set_code=row["set_code"],
            collector_number=str(row["collector_number"]) if row["collector_number"] else None,
            finish=row["finish"],
            floor_price=money(row["floor_price"]) or 0.0,
            avg_price=money(row["avg_price"]) or 0.0,
            vendor_count=int(row["vendor_count"]),
        )
        for row in rows
    ]


def _fetch_card_identity(
    db_conn: duckdb.DuckDBPyConnection, card_uuid: str
) -> tuple[str, str, Optional[str], Optional[int]]:
    try:
        dim_row = fetch_one_dict(
            db_conn,
            "SELECT name, set_code, collector_number, edhrec_rank FROM dim_cards WHERE uuid = ?",
            [card_uuid],
        )
    except Exception as exc:
        raise FeatureStoreError(f"Failed to fetch card metadata: {exc}") from exc

    if dim_row is not None:
        return (
            dim_row["name"] or UNKNOWN_CARD_NAME,
            dim_row["set_code"] or NO_SET_CODE,
            str(dim_row["collector_number"]) if dim_row["collector_number"] else None,
            int(dim_row["edhrec_rank"]) if dim_row["edhrec_rank"] is not None else None,
        )

    fact_row = fetch_one_dict(
        db_conn, "SELECT 1 AS found FROM fact_prices WHERE uuid = ? LIMIT 1", [card_uuid]
    )
    if fact_row is None:
        raise AssetNotFoundError(f"Asset UUID '{card_uuid}' not found in catalog or price records.")
    return UNKNOWN_CARD_NAME, NO_SET_CODE, None, None


def _fetch_variant_count(db_conn: duckdb.DuckDBPyConnection, card_uuid: str) -> int:
    try:
        var_row = fetch_one_dict(
            db_conn,
            """
            SELECT COUNT(DISTINCT d2.uuid) AS variant_count FROM dim_cards d1
            JOIN dim_cards d2 ON d1.name = d2.name
            WHERE d1.uuid = ? AND d2.is_online_only = false
            """,
            [card_uuid],
        )
        if var_row and var_row["variant_count"]:
            return int(var_row["variant_count"])
    except Exception as exc:
        logger.warning("Failed to count variants for %s: %s", card_uuid, exc)
    return 1


def _fetch_price_aggregates(
    db_conn: duckdb.DuckDBPyConnection, card_uuid: str
) -> tuple[str, Optional[float], Optional[float], Optional[float], Optional[str]]:
    finish_row = fetch_one_dict(
        db_conn,
        "SELECT finish FROM fact_card_features WHERE uuid = ? ORDER BY price_date DESC LIMIT 1",
        [card_uuid],
    )
    primary_finish = str(finish_row["finish"]) if finish_row else "normal"

    agg_row = fetch_one_dict(
        db_conn,
        f"""
        WITH latest_vendor_prices AS (
            SELECT vendor, price AS current_price, price_date FROM fact_prices
            WHERE uuid = ? AND finish = ? AND format = 'paper'
              AND list_type = 'retail' AND vendor NOT IN ({NON_USD_VENDORS_SQL})
            QUALIFY ROW_NUMBER() OVER (PARTITION BY vendor ORDER BY price_date DESC) = 1
        )
        SELECT
            MIN(current_price) AS floor_price,
            AVG(current_price) AS avg_price,
            MAX(current_price) AS ceiling_price,
            MAX(price_date) AS latest_price_date
        FROM latest_vendor_prices
        """,
        [card_uuid, primary_finish],
    )
    if not agg_row:
        return primary_finish, None, None, None, None

    latest_date = (
        str(agg_row["latest_price_date"]) if agg_row["latest_price_date"] is not None else None
    )
    return (
        primary_finish,
        money(agg_row["floor_price"]),
        money(agg_row["avg_price"]),
        money(agg_row["ceiling_price"]),
        latest_date,
    )


@router.get(
    "/api/v1/card/summary/{card_uuid}", response_model=CardMarketSummary, tags=["Analytics"]
)
def get_card_summary(card_uuid: str, db_conn: duckdb.DuckDBPyConnection = Depends(get_db)):
    try:
        card_name, set_code, collector_number, edhrec_rank = _fetch_card_identity(
            db_conn, card_uuid
        )
        variant_count = _fetch_variant_count(db_conn, card_uuid)
        primary_finish, floor_price, avg_price, ceiling_price, latest_date = (
            _fetch_price_aggregates(db_conn, card_uuid)
        )
    except ApiError:
        raise
    except Exception as exc:
        raise FeatureStoreError(f"Failed to assemble card summary: {exc}") from exc

    return CardMarketSummary(
        uuid=card_uuid,
        name=card_name,
        set_code=set_code,
        collector_number=collector_number,
        edhrec_rank=edhrec_rank,
        latest_price_date=latest_date,
        total_market_variants=variant_count,
        floor_price=floor_price,
        avg_price=avg_price,
        ceiling_price=ceiling_price,
        primary_vendor=CONSENSUS_VENDOR,
        primary_finish=primary_finish,
    )
