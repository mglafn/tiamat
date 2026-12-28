"""
tiamat/load.py
--------------
Streams MTGJSON AllPrices into DuckDB, filters price glitches, preserves prior
history across rolling feeds, loads dim_cards, and builds analytical tables.
"""

import argparse
import logging
import lzma
import math
import sys
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb
import ijson
import pandas as pd

from tiamat.config import (
    ALL_PRICES_XZ_PATH,
    ANOMALY_DOWNWARD_Z_THRESHOLD,
    ANOMALY_FORWARD_FILL_MAX_DAYS,
    ANOMALY_IQR_TO_SIGMA,
    ANOMALY_MAD_TO_SIGMA,
    ANOMALY_MEDIAN_SCALE_FLOOR_PCT,
    ANOMALY_MIN_SCALE_USD,
    ANOMALY_SPIKE_MULT_THRESHOLD,
    ANOMALY_SPIKE_REVERT_RATIO,
    ANOMALY_WINDOW_DAYS,
    CARDS_CSV_PATH,
    DB_PATH,
    FINISHES,
    LIST_TYPES,
    NO_SET_CODE,
    PRICE_ENUM_DDL,
    PRICE_VENDORS,
    ensure_data_dirs,
)
from tiamat.db import write_connection
from tiamat.features import run_feature_stages

logger = logging.getLogger(__name__)

SUPPORTED_VENDORS = frozenset(PRICE_VENDORS)
SERIES_KEY_SQL = "uuid, vendor, list_type, finish"
# Only these two series drive price/spread features and targets; other retail
# series are kept deduped solely for active_vendors counting.
CORE_PRICING_SERIES_SQL = (
    "(vendor = 'tcgplayer' AND list_type = 'retail')"
    " OR (vendor = 'cardkingdom' AND list_type = 'buylist')"
)


PRICE_BATCH_COLS = [
    "uuid",
    "vendor",
    "list_type",
    "finish",
    "price_date",
    "price",
]

PriceRow = tuple[str, str, str, str, str, float]


def stream_mtg_prices(file_path: Path) -> Iterator[tuple[str, object]]:
    logger.info("Starting stream extraction from %s", file_path)
    opener = lzma.open if file_path.suffix == ".xz" else open
    with opener(file_path, "rb") as f:
        for card_uuid, price_data in ijson.kvitems(f, "data"):
            yield card_uuid, price_data


def _iter_valid_price_rows(raw_file_path: Path) -> Iterator[PriceRow]:
    for uuid, price_data in stream_mtg_prices(raw_file_path):
        if not isinstance(price_data, dict):
            continue
        vendors = price_data.get("paper")
        if not isinstance(vendors, dict):
            continue
        for vendor, vendor_data in vendors.items():
            if vendor not in SUPPORTED_VENDORS or not isinstance(vendor_data, dict):
                continue
            currency = vendor_data.get("currency")
            if not isinstance(currency, str) or currency.upper() != "USD":
                continue
            yield from _iter_vendor_rows(str(uuid), str(vendor), vendor_data)


def _iter_vendor_rows(uuid: str, vendor: str, vendor_data: dict) -> Iterator[PriceRow]:
    for list_type in LIST_TYPES:
        list_data = vendor_data.get(list_type)
        if not isinstance(list_data, dict):
            continue
        for finish in FINISHES:
            date_prices = list_data.get(finish)
            if not isinstance(date_prices, dict):
                continue
            for date_str, price in date_prices.items():
                if isinstance(price, bool):
                    continue
                try:
                    price_float = float(price)
                except (ValueError, TypeError):
                    continue
                if math.isfinite(price_float) and price_float > 0.0:
                    yield (
                        uuid,
                        vendor,
                        list_type,
                        finish,
                        str(date_str),
                        price_float,
                    )


def parse_and_batch_records(
    raw_file_path: Path, batch_size: int = 50000
) -> Generator[pd.DataFrame, None, None]:
    records_batch: list[PriceRow] = []
    for row in _iter_valid_price_rows(raw_file_path):
        records_batch.append(row)
        if len(records_batch) >= batch_size:
            yield pd.DataFrame(records_batch, columns=PRICE_BATCH_COLS)
            records_batch = []

    if records_batch:
        yield pd.DataFrame(records_batch, columns=PRICE_BATCH_COLS)


def load_dimension_cards(conn: duckdb.DuckDBPyConnection, cards_csv_path: Path) -> None:
    posix_path = cards_csv_path.as_posix()
    sql_path = posix_path.replace("'", "''")
    logger.info("Ingesting dimension catalog: %s", posix_path)

    conn.execute("DROP TABLE IF EXISTS temp.main.dim_cards_reject_errors")
    conn.execute("DROP TABLE IF EXISTS temp.main.dim_cards_reject_scans")
    conn.execute("DROP TABLE IF EXISTS dim_cards")
    try:
        conn.execute(f"""
            CREATE TABLE dim_cards AS
            SELECT
                uuid,
                name,
                COALESCE(setCode, '{NO_SET_CODE}') AS set_code,
                number AS collector_number,
                rarity,
                COALESCE(TRY_CAST(isOnlineOnly AS BOOLEAN), false) AS is_online_only
            FROM read_csv_auto(
                '{sql_path}',
                header=true,
                store_rejects=true,
                rejects_table='dim_cards_reject_errors',
                rejects_scan='dim_cards_reject_scans'
            )
            WHERE uuid IS NOT NULL
            QUALIFY ROW_NUMBER() OVER (PARTITION BY uuid ORDER BY name NULLS LAST) = 1
        """)
        try:
            rejected_lines = conn.execute(
                "SELECT COUNT(DISTINCT line) FROM temp.main.dim_cards_reject_errors"
            ).fetchone()[0]
        except duckdb.CatalogException:
            rejected_lines = 0
        if rejected_lines > 0:
            logger.warning(
                "Skipped %s malformed row(s) while reading %s",
                f"{rejected_lines:,}",
                posix_path,
            )
    finally:
        conn.execute("DROP TABLE IF EXISTS temp.main.dim_cards_reject_errors")
        conn.execute("DROP TABLE IF EXISTS temp.main.dim_cards_reject_scans")

    count = conn.execute("SELECT COUNT(*) FROM dim_cards").fetchone()[0]
    logger.info("Table dim_cards created: %s distinct cards", f"{count:,}")


def _stage_raw_prices(conn: duckdb.DuckDBPyConnection, raw_feed_path: Path) -> int:
    conn.execute(PRICE_ENUM_DDL)
    conn.execute("""
        DROP TABLE IF EXISTS raw_fact_prices;
        CREATE TABLE raw_fact_prices (
            uuid VARCHAR,
            vendor price_vendor,
            list_type price_list_type,
            finish price_finish,
            price_date DATE,
            price FLOAT
        );
        """)
    logger.info("Ingesting raw JSON price records into temporary staging")

    for batch_idx, df_batch in enumerate(parse_and_batch_records(raw_feed_path), start=1):
        conn.register("df_batch_view", df_batch)
        conn.execute("""
            INSERT INTO raw_fact_prices
            SELECT
                uuid,
                vendor::price_vendor,
                list_type::price_list_type,
                finish::price_finish,
                parsed_date,
                CAST(price AS FLOAT)
            FROM (
                SELECT *, TRY_CAST(price_date AS DATE) AS parsed_date
                FROM df_batch_view
            )
            WHERE parsed_date IS NOT NULL
            """)
        conn.unregister("df_batch_view")
        logger.info("Batch %03d submitted %s rows", batch_idx, f"{len(df_batch):,}")
    total_rows = conn.execute("SELECT COUNT(*) FROM raw_fact_prices").fetchone()[0]
    logger.info("Staged raw_fact_prices total: %s valid rows", f"{total_rows:,}")
    return total_rows


def _clean_price_anomalies(conn: duckdb.DuckDBPyConnection) -> int:
    logger.info("Applying trailing anomaly and spike-revert filter to core pricing series")
    try:
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE flagged_core AS
            WITH deduped_core AS (
                SELECT {SERIES_KEY_SQL}, price_date, price
                FROM raw_fact_prices
                WHERE {CORE_PRICING_SERIES_SQL}
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY {SERIES_KEY_SQL}, price_date ORDER BY price ASC
                ) = 1
            ),
            rolling_window_stats AS (
                SELECT
                    {SERIES_KEY_SQL}, price_date, price,
                    MEDIAN(price) OVER w AS rolling_median,
                    (
                        QUANTILE_CONT(price, 0.75) OVER w - QUANTILE_CONT(price, 0.25) OVER w
                    ) AS rolling_iqr,
                    LEAD(price, 1) OVER (
                        PARTITION BY {SERIES_KEY_SQL}
                        ORDER BY price_date
                    ) AS next_price
                FROM deduped_core
                WINDOW w AS (
                    PARTITION BY {SERIES_KEY_SQL}
                    ORDER BY price_date
                    RANGE BETWEEN INTERVAL {ANOMALY_WINDOW_DAYS - 1} DAY PRECEDING AND CURRENT ROW
                )
            ),
            absolute_deviations AS (
                SELECT *, ABS(price - rolling_median) AS abs_dev
                FROM rolling_window_stats
            ),
            mad_stats AS (
                SELECT *, MEDIAN(abs_dev) OVER w AS raw_mad
                FROM absolute_deviations
                WINDOW w AS (
                    PARTITION BY {SERIES_KEY_SQL}
                    ORDER BY price_date
                    RANGE BETWEEN INTERVAL {ANOMALY_WINDOW_DAYS - 1} DAY PRECEDING AND CURRENT ROW
                )
            ),
            scale_bounds AS (
                SELECT *,
                    -- Approximate trailing dispersion (each obs uses its own trailing median).
                    GREATEST(
                        {ANOMALY_MAD_TO_SIGMA} * raw_mad,
                        {ANOMALY_IQR_TO_SIGMA} * rolling_iqr,
                        {ANOMALY_MEDIAN_SCALE_FLOOR_PCT} * rolling_median,
                        {ANOMALY_MIN_SCALE_USD}
                    ) AS robust_scale
                FROM mad_stats
            )
            SELECT
                {SERIES_KEY_SQL}, price_date, price,
                CASE
                    -- Downward outlier vs. trailing median (may lag real crashes 1-2 ticks)
                    WHEN ((rolling_median - price) / robust_scale) > {ANOMALY_DOWNWARD_Z_THRESHOLD}
                        THEN 1
                    -- 1-day look-ahead 4x spike-and-revert heuristic (newest tick waits)
                    WHEN next_price IS NOT NULL
                         AND price > (rolling_median * {ANOMALY_SPIKE_MULT_THRESHOLD})
                         AND next_price < (price * {ANOMALY_SPIKE_REVERT_RATIO}) THEN 2
                    ELSE 0
                END::TINYINT AS anomaly_flag
            FROM scale_bounds;
            """)
        flag_rows = conn.execute("""
            SELECT vendor, list_type,
                   SUM(CASE WHEN anomaly_flag = 1 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN anomaly_flag = 2 THEN 1 ELSE 0 END)
            FROM flagged_core
            WHERE anomaly_flag > 0
            GROUP BY vendor, list_type
            ORDER BY vendor, list_type
            """).fetchall()
        if not flag_rows:
            logger.info("Anomaly filter: 0 ticks flagged")
        for vendor, list_type, r1, r2 in flag_rows:
            logger.info(
                "Anomaly filter (%s %s): rule1_downward=%s, rule2_spike_revert=%s",
                vendor,
                list_type,
                f"{r1:,}",
                f"{r2:,}",
            )
        conn.execute(f"""
            DROP TABLE IF EXISTS fact_prices;
            CREATE TABLE fact_prices AS
            WITH core_filled AS (
                SELECT
                    {SERIES_KEY_SQL}, price_date,
                    LAST_VALUE(CASE WHEN anomaly_flag = 0 THEN price END IGNORE NULLS) OVER (
                        PARTITION BY {SERIES_KEY_SQL}
                        ORDER BY price_date
                        RANGE BETWEEN INTERVAL {ANOMALY_FORWARD_FILL_MAX_DAYS} DAY PRECEDING
                              AND CURRENT ROW
                    ) AS price
                FROM flagged_core
            ),
            other_deduped AS (
                SELECT {SERIES_KEY_SQL}, price_date, price
                FROM raw_fact_prices
                WHERE NOT ({CORE_PRICING_SERIES_SQL})
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY {SERIES_KEY_SQL}, price_date ORDER BY price ASC
                ) = 1
            )
            SELECT {SERIES_KEY_SQL}, price_date, price FROM core_filled WHERE price IS NOT NULL
            UNION ALL
            SELECT {SERIES_KEY_SQL}, price_date, price FROM other_deduped;
            """)
    finally:
        conn.execute("DROP TABLE IF EXISTS flagged_core")
    conn.execute("DROP TABLE raw_fact_prices;")
    final_rows = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
    logger.info("Fact prices clean & complete: %s observations", f"{final_rows:,}")
    return final_rows


def _merge_prior_history(conn: duckdb.DuckDBPyConnection, prev_db_path: Path) -> int:
    """Copy prior cleaned rows before each series' new-feed warm-up completes."""
    if not prev_db_path.exists():
        return 0
    if conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0] == 0:
        return 0
    sql_path = prev_db_path.as_posix().replace("'", "''")
    conn.execute(f"ATTACH '{sql_path}' AS prev (READ_ONLY)")
    try:
        tables = {row[0] for row in conn.execute("SHOW TABLES FROM prev").fetchall()}
        if "fact_prices" not in tables:
            return 0
        prev_count, prev_max_date = conn.execute(
            "SELECT COUNT(*), MAX(price_date) FROM prev.fact_prices"
        ).fetchone()
        if prev_max_date is None:
            return 0
        before = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
        # Inclusive RANGE forward-fill spans min_price_date..min_price_date + FORWARD_FILL_MAX_DAYS;
        # keep previously cleaned rows in that warm-up (excluding prev's un-lookahead-checked day).
        warmup_days = ANOMALY_FORWARD_FILL_MAX_DAYS + 1
        conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE merge_cutoffs AS
            SELECT
                {SERIES_KEY_SQL},
                MIN(price_date) AS min_price_date,
                MIN(price_date) + {warmup_days} AS cutoff
            FROM fact_prices
            GROUP BY {SERIES_KEY_SQL}
            """)
        same_series = """
            {a}.uuid = {b}.uuid
            AND CAST({a}.vendor AS VARCHAR) = CAST({b}.vendor AS VARCHAR)
            AND CAST({a}.list_type AS VARCHAR) = CAST({b}.list_type AS VARCHAR)
            AND CAST({a}.finish AS VARCHAR) = CAST({b}.finish AS VARCHAR)
        """
        replaced = conn.execute(
            f"""
            DELETE FROM fact_prices AS n
            USING merge_cutoffs AS c, prev.fact_prices AS p
            WHERE {same_series.format(a="n", b="c")}
              AND {same_series.format(a="n", b="p")}
              AND n.price_date = p.price_date
              AND n.price_date < c.cutoff
              AND p.price_date < ?
            """,
            [prev_max_date],
        ).fetchone()[0]
        conn.execute(
            f"""
            INSERT INTO fact_prices
            SELECT
                p.uuid,
                CAST(p.vendor AS VARCHAR)::price_vendor,
                CAST(p.list_type AS VARCHAR)::price_list_type,
                CAST(p.finish AS VARCHAR)::price_finish,
                p.price_date,
                p.price
            FROM prev.fact_prices p
            LEFT JOIN merge_cutoffs c ON {same_series.format(a="p", b="c")}
            WHERE p.price_date < COALESCE(c.min_price_date, DATE '9999-12-31')
               OR (p.price_date < c.cutoff AND p.price_date < ?)
            """,
            [prev_max_date],
        )
        after = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
        merged = after - before + replaced
        if prev_count > 0 and merged == 0:
            logger.warning(
                "Previous fact_prices is non-empty (%s rows), but 0 prior rows were merged",
                f"{prev_count:,}",
            )
        return merged
    finally:
        conn.execute("DROP TABLE IF EXISTS merge_cutoffs")
        conn.execute("DETACH prev")


@contextmanager
def staged_db_build(output_db: Path, temp_db: Path) -> Iterator[None]:
    """Build into `temp_db` and atomically swap onto `output_db` after writers close."""
    temp_wal = temp_db.with_name(f"{temp_db.name}.wal")
    output_wal = output_db.with_name(f"{output_db.name}.wal")
    temp_db.unlink(missing_ok=True)
    temp_wal.unlink(missing_ok=True)
    try:
        yield
        temp_db.replace(output_db)
        temp_wal.unlink(missing_ok=True)
        output_wal.unlink(missing_ok=True)
    except Exception:
        temp_db.unlink(missing_ok=True)
        temp_wal.unlink(missing_ok=True)
        raise


def run_load_stages(
    conn: duckdb.DuckDBPyConnection,
    *,
    raw_feed_path: Path = ALL_PRICES_XZ_PATH,
    cards_csv_path: Path = CARDS_CSV_PATH,
    prev_db_path: Path | None = None,
) -> tuple[int, int, int, int]:
    """Stage raw prices, clean core series, optionally merge history, and build features."""
    if not raw_feed_path.exists():
        raise FileNotFoundError(
            f"Raw feed file not found at {raw_feed_path}. Run `python -m tiamat.download` first."
        )
    if not cards_csv_path.exists():
        raise FileNotFoundError(
            f"Card catalog not found at {cards_csv_path}. Run `python -m tiamat.download` first."
        )

    staged_rows = _stage_raw_prices(conn, raw_feed_path)
    clean_rows = _clean_price_anomalies(conn)
    if clean_rows == 0:
        raise RuntimeError("Cleaned feed produced 0 rows; aborting to preserve existing database.")
    merged_rows = 0
    if prev_db_path is not None:
        merged_rows = _merge_prior_history(conn, prev_db_path)
        if merged_rows > 0:
            logger.info(
                "Preserved %s older/warm-up observations from %s",
                f"{merged_rows:,}",
                prev_db_path,
            )
    total_rows = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
    load_dimension_cards(conn, cards_csv_path)
    run_feature_stages(conn)
    conn.execute("CHECKPOINT;")
    return staged_rows, clean_rows, merged_rows, total_rows


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(description="Load MTGJSON feeds into DuckDB")
    parser.add_argument(
        "--full-rebuild",
        action="store_true",
        help="Discard existing DuckDB history and load only the current feed",
    )
    args = parser.parse_args()
    ensure_data_dirs(DB_PATH.parent)

    temp_db_path = DB_PATH.with_name(f"{DB_PATH.stem}_load_tmp{DB_PATH.suffix}")
    logger.warning(
        "Standalone load replaces %s without forecasts until `python -m tiamat.model` runs. "
        "Prefer `python run_pipeline.py` for zero-downtime updates.",
        DB_PATH,
    )
    logger.info("Starting DuckDB ingestion pipeline -> %s", DB_PATH)
    started = time.perf_counter()

    try:
        with staged_db_build(DB_PATH, temp_db_path):
            with write_connection(temp_db_path) as conn:
                staged_rows, clean_rows, merged_rows, total_rows = run_load_stages(
                    conn,
                    prev_db_path=None if args.full_rebuild else DB_PATH,
                )
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        sys.exit(1)

    elapsed_s = time.perf_counter() - started
    logger.info(
        "Ingestion complete in %.2fs (staged=%s, cleaned=%s, prior_merged=%s, total=%s)",
        elapsed_s,
        f"{staged_rows:,}",
        f"{clean_rows:,}",
        f"{merged_rows:,}",
        f"{total_rows:,}",
    )


if __name__ == "__main__":
    main()
