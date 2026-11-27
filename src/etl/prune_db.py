"""
src/etl/prune_db.py
-------------------
Prunes the full analytical DuckDB store into a compact serving snapshot while
preserving tracked universes and safely rolling back on failure.
"""

import shutil
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import duckdb

from src.cli.console import print_banner, print_msg, render_summary_table
from src.config import DB_PATH, LEGACY_FULL_DB_PATH, PRUNE_TEMP_DB_PATH
from src.etl.db import PRUNE_DB_CONFIG, write_connection
from src.etl.schema import PRICE_ENUM_DDL

PROD_DB = DB_PATH
TEMP_SRC_DB = PRUNE_TEMP_DB_PATH

# PLACEHOLDER (HQ-07): 700 EDHREC cap meets <50MB budget (scan_buyer_dips.py uses 1500)
TRACKED_EDHREC_MAX = 700
FEATURES_RETAIN_DAYS = 60
TRAINING_RETAIN_DAYS = 30
SERVING_VENDORS_SQL = "'tcgplayer', 'cardkingdom', 'starcitygames'"


@contextmanager
def _swapped_in_place(prod_db: Path, temp_src_db: Path) -> Iterator[None]:
    """Move `prod_db` to `temp_src_db` for rebuild; restore on failure or clean up on success."""
    temp_src_db.unlink(missing_ok=True)
    shutil.move(str(prod_db), str(temp_src_db))
    try:
        yield
    except Exception:
        if temp_src_db.exists():
            prod_db.unlink(missing_ok=True)
            shutil.move(str(temp_src_db), str(prod_db))
        raise
    else:
        temp_src_db.unlink(missing_ok=True)


def _copy_windowed_fact_table(
    conn: duckdb.DuckDBPyConnection, table_name: str, retain_days: int
) -> None:
    conn.execute(f"""
        CREATE TABLE {table_name} AS
        SELECT src_tbl.* EXCLUDE (finish), CAST(src_tbl.finish AS VARCHAR)::price_finish AS finish
        FROM src.{table_name} src_tbl
        JOIN target_tracked_cards t ON src_tbl.uuid = t.uuid
        WHERE src_tbl.price_date >= (
            SELECT MAX(price_date) - INTERVAL {retain_days} DAY FROM src.{table_name}
        );
    """)


def create_production_snapshot() -> None:
    if LEGACY_FULL_DB_PATH.exists():
        print_msg(
            f"[bold yellow]Warning:[/bold yellow] Found stale {LEGACY_FULL_DB_PATH.name}. "
            "Ignoring it to prevent schema regression."
        )

    if not PROD_DB.exists():
        print_msg(
            f"[bold red]Error:[/bold red] Active database not found at [yellow]{PROD_DB}[/yellow]",
            err=True,
        )
        sys.exit(1)

    initial_size_mb = PROD_DB.stat().st_size / (1024 * 1024)
    print_banner(
        "DuckDB Snapshot Pruning Engine (<50MB Budget Target)",
        f"Source: {PROD_DB} ({initial_size_mb:.2f} MB)",
    )

    with (
        _swapped_in_place(PROD_DB, TEMP_SRC_DB),
        write_connection(PROD_DB, PRUNE_DB_CONFIG) as conn,
    ):
        conn.execute(f"ATTACH '{TEMP_SRC_DB.as_posix()}' AS src (READ_ONLY);")
        conn.execute(PRICE_ENUM_DDL)

        conn.execute("""
            CREATE TABLE fact_arbitrage_opportunities AS
            SELECT * EXCLUDE (finish), CAST(finish AS VARCHAR)::price_finish AS finish
            FROM src.fact_arbitrage_opportunities;
        """)

        conn.execute(f"""
            CREATE TEMP TABLE target_tracked_cards AS
            SELECT DISTINCT uuid FROM src.fact_arbitrage_opportunities
            UNION
            SELECT uuid FROM src.dim_cards
            WHERE (edhrec_rank IS NOT NULL AND edhrec_rank <= {TRACKED_EDHREC_MAX})
               OR is_reserved = true;
        """)

        # Features: Retain 60 days so frontend 60D history and 20D Bollinger Bands render intact
        _copy_windowed_fact_table(conn, "fact_card_features", FEATURES_RETAIN_DAYS)
        # Retain recent training/backtest slice so /api/v1/backtest and run_pipeline checks stay valid
        _copy_windowed_fact_table(conn, "fact_training_dataset", TRAINING_RETAIN_DAYS)

        conn.execute("""
            CREATE TABLE dim_cards AS
            SELECT
                d.uuid, d.name, d.set_code, d.collector_number, d.rarity,
                d.edhrec_rank, d.is_online_only, d.is_reserved, d.mana_value,
                d.card_type, d.original_release_date
            FROM src.dim_cards d
            WHERE d.is_online_only = false
              AND d.uuid IN (SELECT DISTINCT uuid FROM target_tracked_cards);
        """)

        conn.execute(f"""
            CREATE TABLE fact_prices AS
            WITH ranked_prices AS (
                SELECT
                    uuid, format, vendor, list_type,
                    CAST(finish AS VARCHAR)::price_finish AS finish, price_date, price,
                    ROW_NUMBER() OVER (
                        PARTITION BY uuid, finish, vendor
                        ORDER BY price_date DESC
                    ) AS rn
                FROM src.fact_prices
                WHERE format = 'paper'
                  AND list_type = 'retail'
                  AND vendor IN ({SERVING_VENDORS_SQL})
                  AND uuid IN (SELECT uuid FROM dim_cards)
            )
            SELECT uuid, format, vendor, list_type, finish, price_date, price
            FROM ranked_prices
            WHERE rn = 1;
        """)

        conn.execute("CREATE INDEX IF NOT EXISTS idx_dim_cards_name ON dim_cards(name);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_dim_cards_uuid ON dim_cards(uuid);")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_arb_spread "
            "ON fact_arbitrage_opportunities(price_spread DESC);"
        )

        conn.execute("CHECKPOINT;")
        conn.execute("VACUUM;")
        conn.execute("DETACH src;")

    size_mb = PROD_DB.stat().st_size / (1024 * 1024)
    reduction_pct = (
        ((initial_size_mb - size_mb) / initial_size_mb) * 100 if initial_size_mb > 0 else 0.0
    )
    render_summary_table(
        "[bold green]Production Snapshot Pruning Complete[/bold green]",
        columns=[
            ("Database Stage", {"style": "bold white"}),
            ("Size", {"justify": "right", "style": "cyan"}),
            ("Compression Delta", {"justify": "right", "style": "bold green"}),
        ],
        rows=[
            ("Source Snapshot", f"{initial_size_mb:.2f} MB", "—"),
            (
                "Pruned Production DB",
                f"{size_mb:.2f} MB",
                f"-{reduction_pct:.1f}% ({initial_size_mb - size_mb:.1f} MB saved)",
            ),
        ],
    )
    print_msg(
        f"\n[bold green]✓ Production snapshot deployed:[/bold green] "
        f"[white]{PROD_DB}[/white] ({size_mb:.2f} MB)\n"
    )


if __name__ == "__main__":
    create_production_snapshot()
