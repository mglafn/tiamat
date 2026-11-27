"""Cross-venue spatial arbitrage order-book route."""

from typing import List, Optional

import duckdb
from fastapi import APIRouter, Depends, Query

from src.analytics.results import money
from src.api.deps import get_db
from src.api.errors import FeatureStoreError
from src.api.schemas import ArbitrageOpportunity
from src.etl.db import fetch_dicts
from src.etl.schema import FINISHES, NO_SET_CODE

router = APIRouter()


@router.get("/api/v1/arbitrage", response_model=List[ArbitrageOpportunity], tags=["Analytics"])
def get_arbitrage(
    min_spread: float = Query(0.00),
    finish: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    params: list[object] = [float(min_spread)]
    finish_clause = "AND f.finish = ?" if finish and finish.lower() in FINISHES else ""
    if finish_clause:
        params.append(finish.lower())
    params.append(int(limit))

    query = f"""
        SELECT
            f.uuid,
            COALESCE(d.name, f.uuid) AS name,
            COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code,
            d.collector_number,
            CAST(f.price_date AS VARCHAR) AS price_date,
            f.finish,
            f.tcg_price,
            f.ck_price,
            f.price_spread,
            f.spread_pct
        FROM fact_arbitrage_opportunities f
        LEFT JOIN dim_cards d ON f.uuid = d.uuid
        WHERE f.price_spread >= ? {finish_clause}
        ORDER BY f.price_spread DESC LIMIT ?
    """
    try:
        rows = fetch_dicts(db_conn, query, params)
    except Exception as exc:
        raise FeatureStoreError(f"Arbitrage query failed: {exc}") from exc

    return [
        ArbitrageOpportunity(
            uuid=row["uuid"],
            name=row["name"],
            set_code=row["set_code"],
            collector_number=str(row["collector_number"]) if row["collector_number"] else None,
            price_date=str(row["price_date"]),
            finish=row["finish"],
            tcg_price=money(row["tcg_price"]) or 0.0,
            ck_price=money(row["ck_price"]) or 0.0,
            price_spread=money(row["price_spread"]) or 0.0,
            spread_pct=money(row["spread_pct"]) or 0.0,
        )
        for row in rows
    ]
