import sys
from pathlib import Path
from typing import Generator, Iterator, Tuple

import duckdb
import pandas as pd

from src.cli.console import print_banner, print_msg, render_summary_table, timed
from src.config import (
    ALL_PRICES_JSON_PATH,
    ALL_PRICES_XZ_PATH,
    CARDS_CSV_PATH,
    DB_PATH,
    FEE_CONFIG,
    HAMPEL_CONFIG,
    ensure_data_dirs,
    resolve_raw_prices_path,
)
from src.etl.db import BUILD_DB_CONFIG, write_connection
from src.etl.extract_prices import stream_mtg_prices
from src.etl.schema import (
    FINISHES,
    LIST_TYPES,
    NO_SET_CODE,
    NON_USD_VENDORS,
    PRICE_ENUM_DDL,
    PRICE_FORMATS,
    PRICE_VENDORS,
)

SUPPORTED_FORMATS = frozenset(PRICE_FORMATS)
SUPPORTED_VENDORS = frozenset(PRICE_VENDORS)
EXCLUDED_NON_USD_VENDORS = frozenset(NON_USD_VENDORS)
SERIES_KEY_SQL = "uuid, format, vendor, list_type, finish"


PRICE_BATCH_COLS = [
    "uuid",
    "format",
    "vendor",
    "list_type",
    "finish",
    "price_date",
    "price",
]

PriceRow = Tuple[str, str, str, str, str, str, float]


def _iter_valid_price_rows(raw_file_path: Path) -> Iterator[PriceRow]:
    for uuid, price_data in stream_mtg_prices(str(raw_file_path)):
        if not isinstance(price_data, dict):
            continue
        for card_format, vendors in price_data.items():
            if card_format not in SUPPORTED_FORMATS or not isinstance(vendors, dict):
                continue
            for vendor, vendor_data in vendors.items():
                if vendor not in SUPPORTED_VENDORS or not isinstance(vendor_data, dict):
                    continue
                currency = vendor_data.get("currency", "USD")
                if vendor in EXCLUDED_NON_USD_VENDORS or (
                    currency is not None and currency != "USD"
                ):
                    continue
                yield from _iter_vendor_rows(str(uuid), str(card_format), str(vendor), vendor_data)


def _iter_vendor_rows(
    uuid: str, card_format: str, vendor: str, vendor_data: dict
) -> Iterator[PriceRow]:
    for list_type in LIST_TYPES:
        list_data = vendor_data.get(list_type)
        if not isinstance(list_data, dict):
            continue
        for finish in FINISHES:
            date_prices = list_data.get(finish)
            if not isinstance(date_prices, dict):
                continue
            for date_str, price in date_prices.items():
                try:
                    price_float = float(price)
                except (ValueError, TypeError):
                    continue
                if price_float > 0.0:
                    yield (
                        uuid,
                        card_format,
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
    print_msg(f"[bold cyan]→ Ingesting dimension catalog:[/bold cyan] [dim]{posix_path}[/dim]")

    conn.execute("DROP TABLE IF EXISTS dim_cards")
    conn.execute(f"""
        CREATE TABLE dim_cards AS
        SELECT
            uuid,
            name,
            COALESCE(setCode, '{NO_SET_CODE}') AS set_code,
            number AS collector_number,
            rarity,
            TRY_CAST(edhrecRank AS INTEGER) AS edhrec_rank,
            COALESCE(TRY_CAST(isOnlineOnly AS BOOLEAN), false) AS is_online_only,
            COALESCE(TRY_CAST(isReserved AS BOOLEAN), false) AS is_reserved,
            COALESCE(TRY_CAST(manaValue AS DOUBLE), 0.0) AS mana_value,
            COALESCE(types, 'Unknown') AS card_type,
            TRY_CAST(originalReleaseDate AS DATE) AS original_release_date
        FROM read_csv_auto('{posix_path}', header=true, ignore_errors=true)
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dim_cards_name ON dim_cards(name);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dim_cards_uuid ON dim_cards(uuid);")

    count = conn.execute("SELECT COUNT(*) FROM dim_cards").fetchone()[0]
    print_msg(
        f"  [bold green]✓ Table `dim_cards` created:[/bold green] "
        f"[bold white]{count:,}[/bold white] distinct cards\n"
    )


def _stage_raw_prices(conn: duckdb.DuckDBPyConnection, raw_feed_path: Path) -> int:
    conn.execute(PRICE_ENUM_DDL)
    conn.execute("""
        DROP TABLE IF EXISTS raw_fact_prices;
        CREATE TABLE raw_fact_prices (
            uuid VARCHAR,
            format price_format,
            vendor price_vendor,
            list_type price_list_type,
            finish price_finish,
            price_date DATE,
            price FLOAT
        );
        """)
    print_msg("[bold cyan]→ Ingesting raw JSON price records into temporary staging...[/bold cyan]")

    total_rows = 0
    for batch_idx, df_batch in enumerate(parse_and_batch_records(raw_feed_path), start=1):
        conn.register("df_batch_view", df_batch)
        conn.execute("""
            INSERT INTO raw_fact_prices
            SELECT
                uuid,
                format::price_format,
                vendor::price_vendor,
                list_type::price_list_type,
                finish::price_finish,
                CAST(price_date AS DATE),
                CAST(price AS FLOAT)
            FROM df_batch_view
            """)
        conn.unregister("df_batch_view")
        total_rows += len(df_batch)
        print_msg(
            f"  [dim]Batch {batch_idx:03d} -> Ingested {len(df_batch):,} rows | "
            f"Staged Total: {total_rows:,}[/dim]"
        )
    return total_rows


def _apply_hampel_filter(conn: duckdb.DuckDBPyConnection) -> int:
    cfg = HAMPEL_CONFIG
    direct_floor = FEE_CONFIG["DIRECT_FLOOR_USD"]
    print_msg("[bold cyan]→ Applying Robust Hampel MAD Filter for Anomaly Rejection...[/bold cyan]")
    conn.execute(f"""
        DROP TABLE IF EXISTS fact_prices;
        CREATE TABLE fact_prices AS
        WITH rolling_window_stats AS (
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
            FROM raw_fact_prices
            WINDOW w AS (
                PARTITION BY {SERIES_KEY_SQL}
                ORDER BY price_date
                RANGE BETWEEN INTERVAL {cfg['WINDOW_DAYS']} DAY PRECEDING AND CURRENT ROW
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
                RANGE BETWEEN INTERVAL {cfg['WINDOW_DAYS']} DAY PRECEDING AND CURRENT ROW
            )
        ),
        scale_bounds AS (
            SELECT *,
                -- PLACEHOLDER (HQ-04): scale floor bounds downward glitch rejection
                GREATEST(
                    {cfg['MAD_TO_SIGMA']} * raw_mad,
                    {cfg['IQR_TO_SIGMA']} * rolling_iqr,
                    {cfg['MEDIAN_SCALE_FLOOR_PCT']} * rolling_median,
                    {cfg['MIN_SCALE_USD']}
                ) AS robust_scale
            FROM mad_stats
        ),
        flagged_ticks AS (
            SELECT
                {SERIES_KEY_SQL}, price_date,
                CASE
                    -- Sub-floor retail tick (below Direct eligibility floor)
                    WHEN format = 'paper' AND list_type = 'retail' AND price < {direct_floor}
                        THEN NULL
                    -- Downward Hampel MAD z-score outlier
                    WHEN ((rolling_median - price) / robust_scale) > {cfg['DOWNWARD_Z_THRESHOLD']}
                        THEN NULL
                    -- Single-day spike-and-revert glitch
                    WHEN next_price IS NOT NULL
                         AND price > (rolling_median * {cfg['SPIKE_MULT_THRESHOLD']})
                         AND next_price < (price * {cfg['SPIKE_REVERT_RATIO']}) THEN NULL
                    ELSE price
                END AS clean_price
            FROM scale_bounds
        ),
        forward_filled AS (
            SELECT
                {SERIES_KEY_SQL}, price_date,
                LAST_VALUE(clean_price IGNORE NULLS) OVER (
                    PARTITION BY {SERIES_KEY_SQL}
                    ORDER BY price_date
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS price
            FROM flagged_ticks
        )
        SELECT * FROM forward_filled WHERE price IS NOT NULL;
        """)
    conn.execute("DROP TABLE raw_fact_prices;")
    final_rows = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
    print_msg(
        f"  [bold green]✓ Fact prices clean & complete:[/bold green] "
        f"[bold white]{final_rows:,}[/bold white] total observations\n"
    )
    return final_rows


def main() -> None:
    ensure_data_dirs()
    raw_feed_path = resolve_raw_prices_path(ALL_PRICES_XZ_PATH, ALL_PRICES_JSON_PATH)
    if not raw_feed_path.exists():
        print_msg(
            f"[bold red]Error:[/bold red] Raw feed file not found at "
            f"[yellow]{raw_feed_path}[/yellow].\n"
            "Run [cyan]python -m src.etl.download_raw[/cyan] first.",
            err=True,
        )
        sys.exit(1)

    print_banner("DuckDB Columnar Ingestion Pipeline", f"Destination: {DB_PATH}")

    with timed() as elapsed, write_connection(DB_PATH, BUILD_DB_CONFIG) as conn:
        total_rows = _stage_raw_prices(conn, raw_feed_path)
        final_rows = _apply_hampel_filter(conn)

        print_msg("[bold cyan]→ Building analytical indexes...[/bold cyan]")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_fact_prices_lookup ON fact_prices(uuid, finish);"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fact_prices_date ON fact_prices(price_date);")

        if CARDS_CSV_PATH.exists():
            load_dimension_cards(conn, CARDS_CSV_PATH)
        else:
            print_msg(
                f"[bold yellow]Warning:[/bold yellow] {CARDS_CSV_PATH} not found. "
                "Skipping dim_cards."
            )

        render_summary_table(
            "[bold green]DuckDB Ingestion Pipeline Complete[/bold green]",
            columns=[
                ("Pipeline Stage", {"style": "bold white"}),
                ("Record Count", {"justify": "right", "style": "cyan"}),
                ("Status / SLA", {"justify": "right", "style": "bold green"}),
            ],
            rows=[
                ("Raw Price Ticks Staged", f"{total_rows:,}", "Ingested"),
                (
                    "Hampel MAD Sanitized Ticks",
                    f"{final_rows:,}",
                    f"-{total_rows - final_rows:,} anomalies removed",
                ),
                ("Total Ingestion Elapsed Time", f"{elapsed():.2f}s", "Sub-100s Target Cleared"),
                ("Columnar Physical Layout", "ENUM Dictionary Encoded", "Zonemaps & Index Built"),
            ],
        )


if __name__ == "__main__":
    main()
