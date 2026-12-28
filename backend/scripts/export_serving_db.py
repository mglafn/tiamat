"""
backend/scripts/export_serving_db.py
------------------------------------
Exports a slim, read-only DuckDB snapshot containing only the rows and columns
queried by `tiamat.api`.
"""

import argparse
from pathlib import Path

import duckdb

from tiamat.config import DB_PATH, FEATURE_COLS, PRICE_ENUM_DDL


def export_serving_db(src_path: Path, dst_path: Path, *, history_days: int = 60) -> None:
    if not src_path.exists():
        raise FileNotFoundError(f"Source database not found: {src_path}")
    if history_days < 1:
        raise ValueError("history_days must be >= 1")
    if src_path.resolve() == dst_path.resolve():
        raise ValueError("Destination path must differ from source path.")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.unlink(missing_ok=True)
    dst_path.with_name(f"{dst_path.name}.wal").unlink(missing_ok=True)

    src_sql = src_path.resolve().as_posix().replace("'", "''")
    latest_feature_cols = ",\n                    ".join(
        f"CASE WHEN rn = 1 THEN {col} END AS {col}" for col in FEATURE_COLS
    )

    conn = duckdb.connect(str(dst_path))
    try:
        conn.execute(PRICE_ENUM_DDL)
        conn.execute(f"ATTACH '{src_sql}' AS src (READ_ONLY)")
        try:
            conn.execute("""
                CREATE TABLE dim_model_metadata AS
                SELECT payload_json FROM src.dim_model_metadata;
            """)
            conn.execute("""
                CREATE TABLE fact_forecasts AS
                SELECT
                    uuid,
                    CAST(finish AS VARCHAR)::price_finish AS finish,
                    price_date,
                    current_price,
                    spike_prob
                FROM src.fact_forecasts
                ORDER BY spike_prob DESC, uuid ASC, finish ASC;
            """)
            conn.execute("""
                CREATE TABLE dim_cards AS
                SELECT uuid, name, set_code, collector_number, rarity, is_online_only
                FROM src.dim_cards
                WHERE uuid IN (SELECT DISTINCT uuid FROM src.fact_forecasts)
                ORDER BY uuid;
            """)
            conn.execute(f"""
                CREATE TABLE fact_card_features AS
                WITH scored_uuids AS (
                    SELECT DISTINCT uuid FROM src.fact_forecasts
                ),
                windowed AS (
                    SELECT
                        f.*,
                        MAX(f.price_date) OVER (PARTITION BY f.uuid, f.finish) AS max_date,
                        ROW_NUMBER() OVER (
                            PARTITION BY f.uuid, f.finish ORDER BY f.price_date DESC
                        ) AS rn
                    FROM src.fact_card_features f
                    JOIN scored_uuids s ON f.uuid = s.uuid
                )
                SELECT
                    uuid,
                    CAST(finish AS VARCHAR)::price_finish AS finish,
                    price_date,
                    CAST(ROUND(current_price, 2) AS FLOAT) AS current_price,
                    CAST(ROUND(sma_7, 2) AS FLOAT) AS sma_7,
                    {latest_feature_cols}
                FROM windowed
                WHERE DATE_DIFF('day', price_date, max_date) < {history_days}
                ORDER BY uuid, finish, price_date;
            """)
        finally:
            conn.execute("DETACH src")
        conn.execute("CHECKPOINT;")
    finally:
        conn.close()

    src_mb = src_path.stat().st_size / (1024 * 1024)
    dst_mb = dst_path.stat().st_size / (1024 * 1024)
    print(f"Exported {dst_path}: {src_mb:.1f} MB -> {dst_mb:.1f} MB ({dst_mb / src_mb:.1%})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export slim serving-only DuckDB snapshot")
    parser.add_argument("--src", type=Path, default=DB_PATH)
    parser.add_argument("--dst", type=Path, default=DB_PATH.with_name("serving.duckdb"))
    parser.add_argument("--history-days", type=int, default=60)
    args = parser.parse_args()
    export_serving_db(args.src, args.dst, history_days=args.history_days)


if __name__ == "__main__":
    main()