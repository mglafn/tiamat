"""
tiamat/api.py
---------------
Read-only FastAPI service backed strictly by DuckDB (zero ML runtime imports).
Serves batch-scored 7-day spike probabilities, model evaluation, history, and search.
"""

import json
import logging
import math
from datetime import date
from pathlib import Path
from typing import Literal

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from tiamat.config import (
    DB_PATH,
    FEATURE_COLS,
    MIN_PRICE_USD,
    NO_SET_CODE,
    QUOTE_MAX_STALENESS_DAYS,
    UNKNOWN_CARD_NAME,
)
from tiamat.db import fetch_dicts, fetch_one_dict, read_only_connection
from tiamat.schemas import (
    CardMarketSummary,
    CardSearchResult,
    HealthCheck,
    ModelInfoResponse,
    PredictionResponse,
    PriceHistoryPoint,
    SignalItem,
)

logger = logging.getLogger(__name__)
DB_TABLES = frozenset({"dim_cards", "fact_prices", "fact_card_features"})
MODEL_TABLES = frozenset({"fact_forecasts", "dim_model_metadata"})
SIGNAL_ORDER_COLS = {
    "spike_prob": "f.spike_prob",
    "current_price": "f.current_price",
}


def get_db_path(request: Request) -> Path:
    return getattr(request.app.state, "db_path", DB_PATH)


def get_db(db_path: Path = Depends(get_db_path)):
    if not db_path.exists():
        raise HTTPException(status_code=503, detail="Database file missing. Run pipeline first.")
    cm = read_only_connection(db_path)
    try:
        conn = cm.__enter__()
    except Exception as exc:
        logger.exception("Failed to open DuckDB connection for %s", db_path)
        raise HTTPException(status_code=503, detail="Database unavailable or locked.") from exc
    try:
        yield conn
    finally:
        cm.__exit__(None, None, None)


app = FastAPI(title="Tiamat Forecast API", version="0.2.0")
app.state.db_path = DB_PATH


@app.exception_handler(duckdb.CatalogException)
def handle_catalog_exception(_request: Request, exc: duckdb.CatalogException) -> JSONResponse:
    logger.exception("DuckDB catalog error: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Forecast snapshot missing. Run `python -m tiamat.model`."},
    )


@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/docs")


@app.get("/health", response_model=HealthCheck, tags=["System"])
def health_check(db_path: Path = Depends(get_db_path)):
    db_connected = False
    model_loaded = False
    snapshot_date: str | None = None
    snapshot_stale = False
    if db_path.exists():
        try:
            with read_only_connection(db_path) as conn:
                tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
                db_connected = DB_TABLES.issubset(tables)
                if MODEL_TABLES.issubset(tables):
                    meta_count = conn.execute("SELECT COUNT(*) FROM dim_model_metadata").fetchone()[
                        0
                    ]
                    forecast_count, max_price_date = conn.execute(
                        "SELECT COUNT(*), MAX(price_date) FROM fact_forecasts"
                    ).fetchone()
                    model_loaded = meta_count > 0 and forecast_count > 0
                    if model_loaded and max_price_date is not None:
                        snapshot_date = str(max_price_date)
                        snapshot_stale = (date.today() - max_price_date).days > (
                            QUOTE_MAX_STALENESS_DAYS
                        )
        except Exception:
            logger.exception("Health check failed for %s", db_path)
            db_connected = False
            model_loaded = False
            snapshot_date = None
            snapshot_stale = False
    return HealthCheck(
        status="healthy" if db_connected and model_loaded else "degraded",
        db_connected=db_connected,
        model_loaded=model_loaded,
        snapshot_date=snapshot_date,
        snapshot_stale=snapshot_stale,
    )


@app.get("/api/v1/signals", response_model=list[SignalItem], tags=["Watchlist"])
def get_signals(
    finish: Literal["normal", "foil", "etched"] | None = Query(None),
    min_price: float = Query(MIN_PRICE_USD, ge=MIN_PRICE_USD),
    sort: Literal["spike_prob", "current_price"] = Query("spike_prob"),
    limit: int = Query(100, ge=1, le=200),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    params: list[object] = [float(min_price)]
    finish_clause = ""
    if finish is not None:
        finish_clause = "AND f.finish = ?"
        params.append(finish)
    params.append(int(limit))
    order_col = SIGNAL_ORDER_COLS[sort]
    # Keep list filter relative to DB max so paused ETL does not empty the watchlist.
    query = f"""
        SELECT f.uuid,
               COALESCE(d.name, f.uuid) AS name,
               COALESCE(d.set_code, '{NO_SET_CODE}') AS set_code,
               f.finish,
               CAST(f.price_date AS VARCHAR) AS price_date,
               ROUND(f.current_price, 2) AS current_price,
               ROUND(f.spike_prob, 4) AS spike_prob
        FROM fact_forecasts f
        LEFT JOIN dim_cards d ON f.uuid = d.uuid
        WHERE f.current_price >= ? {finish_clause}
          AND DATE_DIFF('day', f.price_date, (SELECT MAX(price_date) FROM fact_forecasts))
              <= {QUOTE_MAX_STALENESS_DAYS}
        ORDER BY {order_col} DESC, f.spike_prob DESC, f.uuid ASC, f.finish ASC
        LIMIT ?
    """
    return [SignalItem(**row) for row in fetch_dicts(db_conn, query, params)]


@app.get("/api/v1/model", response_model=ModelInfoResponse, tags=["Watchlist"])
def get_model_info(db_conn: duckdb.DuckDBPyConnection = Depends(get_db)):
    row = db_conn.execute("SELECT payload_json FROM dim_model_metadata LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(
            status_code=503, detail="Model metadata missing. Run `python -m tiamat.model`."
        )
    return ModelInfoResponse.model_validate_json(row[0])


@app.get(
    "/api/v1/card/history/{card_uuid}",
    response_model=list[PriceHistoryPoint],
    tags=["Analytics"],
)
def get_card_history(
    card_uuid: str,
    finish: Literal["normal", "foil", "etched"] = Query("normal"),
    days: int = Query(60, ge=1, le=730),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    query = """
        WITH card_history AS (
            SELECT price_date, current_price, sma_7, MAX(price_date) OVER () AS max_date
            FROM fact_card_features
            WHERE uuid = ? AND finish = ?
        )
        SELECT CAST(price_date AS VARCHAR) AS price_date,
               ROUND(current_price, 2) AS price,
               ROUND(sma_7, 2) AS sma_7
        FROM card_history
        WHERE DATE_DIFF('day', price_date, max_date) < ?
        ORDER BY price_date ASC
    """
    rows = fetch_dicts(db_conn, query, [card_uuid, finish, days])
    if not rows:
        raise HTTPException(
            status_code=404,
            detail=f"Price history not found for card '{card_uuid}' ({finish}).",
        )
    return [PriceHistoryPoint(**row) for row in rows]


@app.get("/api/v1/search", response_model=list[CardSearchResult], tags=["Search"])
def search_card_by_name(
    name: str = Query(..., min_length=2),
    limit: int = Query(20, ge=1, le=100),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    stripped = name.strip()
    if len(stripped) < 2:
        raise HTTPException(
            status_code=422,
            detail="Search query must contain at least 2 non-whitespace characters.",
        )
    escaped = stripped.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    query = """
        SELECT d.uuid,
               d.name,
               d.set_code,
               CAST(d.collector_number AS VARCHAR) AS collector_number,
               f.finish,
               ROUND(f.current_price, 2) AS current_price
        FROM fact_forecasts f
        JOIN dim_cards d ON f.uuid = d.uuid
        WHERE d.name ILIKE ? ESCAPE '!'
          AND COALESCE(d.is_online_only, false) = false
          AND DATE_DIFF('day', f.price_date, (SELECT MAX(price_date) FROM fact_forecasts))
              <= ?
        ORDER BY f.current_price DESC, d.name ASC, d.set_code ASC, d.uuid ASC
        LIMIT ?
    """
    rows = fetch_dicts(db_conn, query, [f"%{escaped}%", QUOTE_MAX_STALENESS_DAYS, limit])
    return [CardSearchResult(**row) for row in rows]


@app.get(
    "/api/v1/card/summary/{card_uuid}",
    response_model=CardMarketSummary,
    tags=["Analytics"],
)
def get_card_summary(card_uuid: str, db_conn: duckdb.DuckDBPyConnection = Depends(get_db)):
    row = fetch_one_dict(
        db_conn,
        f"""
        SELECT uuid,
               COALESCE(name, '{UNKNOWN_CARD_NAME}') AS name,
               COALESCE(set_code, '{NO_SET_CODE}') AS set_code,
               CAST(collector_number AS VARCHAR) AS collector_number
        FROM dim_cards
        WHERE uuid = ?
        """,
        [card_uuid],
    )
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"Card UUID '{card_uuid}' not found in catalog."
        )
    return CardMarketSummary(**row)


def _clean_feature_value(value: object) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, (bool, int)):
        return int(value)
    num = float(value)
    return round(num, 4) if math.isfinite(num) else None


@app.get("/api/v1/forecast/{card_uuid}", response_model=PredictionResponse, tags=["Watchlist"])
def get_forecast(
    card_uuid: str,
    finish: Literal["normal", "foil", "etched"] = Query("normal"),
    db_conn: duckdb.DuckDBPyConnection = Depends(get_db),
):
    feature_cols_sql = ", ".join(f"cf.{col}" for col in FEATURE_COLS)
    row = fetch_one_dict(
        db_conn,
        f"""
        SELECT f.uuid,
               f.finish,
               COALESCE(NULLIF(LOWER(TRIM(d.rarity)), ''), 'unknown') AS rarity,
               f.price_date,
               ROUND(f.current_price, 2) AS current_price,
               ROUND(f.spike_prob, 4) AS spike_prob,
               m.payload_json,
               {feature_cols_sql}
        FROM fact_forecasts f
        LEFT JOIN (SELECT payload_json FROM dim_model_metadata LIMIT 1) m ON true
        LEFT JOIN dim_cards d ON f.uuid = d.uuid
        LEFT JOIN fact_card_features cf
            ON f.uuid = cf.uuid AND f.finish = cf.finish AND f.price_date = cf.price_date
        WHERE f.uuid = ? AND f.finish = ?
        LIMIT 1
        """,
        [card_uuid, finish],
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Forecast not found for finish '{finish}' (min ${MIN_PRICE_USD:.2f}).",
        )
    if row["payload_json"] is None:
        raise HTTPException(
            status_code=503, detail="Model metadata missing. Run `python -m tiamat.model`."
        )
    price_date: date = row["price_date"]
    spike_prob_threshold = float(json.loads(row["payload_json"])["spike_prob_threshold"])
    features = {col: _clean_feature_value(row[col]) for col in FEATURE_COLS}
    return PredictionResponse(
        uuid=row["uuid"],
        finish=row["finish"],
        rarity=row["rarity"],
        asof_date=str(price_date),
        is_stale=(date.today() - price_date).days > QUOTE_MAX_STALENESS_DAYS,
        current_price=row["current_price"],
        spike_prob=row["spike_prob"],
        spike_prob_threshold=spike_prob_threshold,
        features=features,
    )
