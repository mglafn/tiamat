"""
test/test_etl_and_pipeline.py
-----------------------------
Deterministic tests for Hampel anomaly filtering, database snapshot pruning,
and run_pipeline orchestration checks.
"""

from datetime import date, timedelta
from pathlib import Path
import sys
import duckdb
import pytest

import run_pipeline
from src.etl import prune_db
from src.etl.load_duckdb import _apply_hampel_filter
from src.etl.schema import PRICE_ENUM_DDL


def test_hampel_filter_rejects_glitches_and_preserves_valid_moves():
    conn = duckdb.connect(":memory:")
    try:
        conn.execute(PRICE_ENUM_DDL)
        conn.execute(
            """
            CREATE TABLE raw_fact_prices (
                uuid VARCHAR,
                format price_format,
                vendor price_vendor,
                list_type price_list_type,
                finish price_finish,
                price_date DATE,
                price FLOAT
            );
            """
        )
        start = date(2026, 9, 1)
        rows = []
        # Downward crash glitch on day 5 ($10 -> $1 -> $10)
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 1.0, 10.0]):
            rows.append(("down-glitch", "paper", "tcgplayer", "retail", "normal", start + timedelta(days=i), p))
        # Single-day 4x spike reversion on day 5 ($10 -> $50 -> $10)
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 50.0, 10.0]):
            rows.append(("up-glitch", "paper", "tcgplayer", "retail", "normal", start + timedelta(days=i), p))
        # Characterizes sub-$0.40 retail forward-fill (HQ-04)
        for i, p in enumerate([10.0, 10.0, 0.35]):
            rows.append(("sub-floor", "paper", "tcgplayer", "retail", "normal", start + timedelta(days=i), p))
        # Valid non-glitch upward move
        for i, p in enumerate([10.0, 10.0, 12.0]):
            rows.append(("valid-move", "paper", "tcgplayer", "retail", "normal", start + timedelta(days=i), p))

        conn.executemany("INSERT INTO raw_fact_prices VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        total_rows = _apply_hampel_filter(conn)
        assert total_rows == 20

        down_glitch_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'down-glitch' AND price_date = ?",
            [start + timedelta(days=5)],
        ).fetchone()[0]
        assert down_glitch_p == pytest.approx(10.0)

        up_glitch_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'up-glitch' AND price_date = ?",
            [start + timedelta(days=5)],
        ).fetchone()[0]
        assert up_glitch_p == pytest.approx(10.0)

        sub_floor_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'sub-floor' AND price_date = ?",
            [start + timedelta(days=2)],
        ).fetchone()[0]
        assert sub_floor_p == pytest.approx(10.0)

        valid_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'valid-move' AND price_date = ?",
            [start + timedelta(days=2)],
        ).fetchone()[0]
        assert valid_p == pytest.approx(12.0)
    finally:
        conn.close()


@pytest.mark.placeholder_policy
def test_prune_db_retains_tracked_universe_and_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    prod_db = tmp_path / "prod.duckdb"
    temp_db = tmp_path / "temp_src.duckdb"
    monkeypatch.setattr(prune_db, "PROD_DB", prod_db)
    monkeypatch.setattr(prune_db, "TEMP_SRC_DB", temp_db)

    conn = duckdb.connect(str(prod_db))
    conn.execute(PRICE_ENUM_DDL)
    conn.execute(
        """
        CREATE TABLE dim_cards (
            uuid VARCHAR, name VARCHAR, set_code VARCHAR, collector_number VARCHAR,
            rarity VARCHAR, edhrec_rank INTEGER, is_online_only BOOLEAN, is_reserved BOOLEAN,
            mana_value DOUBLE, card_type VARCHAR, original_release_date DATE
        );
        CREATE TABLE fact_prices (
            uuid VARCHAR, format price_format, vendor price_vendor,
            list_type price_list_type, finish price_finish, price_date DATE, price FLOAT
        );
        CREATE TABLE fact_card_features (
            uuid VARCHAR, finish VARCHAR, price_date DATE, current_price DOUBLE
        );
        CREATE TABLE fact_training_dataset (
            uuid VARCHAR, finish VARCHAR, price_date DATE, current_price DOUBLE,
            target_return_7d_pct DOUBLE
        );
        CREATE TABLE fact_arbitrage_opportunities (
            uuid VARCHAR, price_date DATE, finish VARCHAR,
            tcg_price DOUBLE, ck_price DOUBLE, price_spread DOUBLE, spread_pct DOUBLE
        );
        """
    )
    latest = date(2026, 9, 15)
    old_90 = latest - timedelta(days=90)
    old_45 = latest - timedelta(days=45)

    conn.executemany(
        "INSERT INTO dim_cards VALUES (?, ?, 'TST', '1', 'rare', ?, false, ?, 2.0, 'Creature', ?)",
        [
            ("arb-card", "Arb Card", 2000, False, date(2020, 1, 1)),
            ("keep-staple", "Staple Card", 500, False, date(2020, 1, 1)),
            ("keep-reserved", "RL Card", 5000, True, date(1995, 1, 1)),
            ("drop-rank-1200", "Bulk Card", 1200, False, date(2022, 1, 1)),
        ],
    )
    conn.execute(
        "INSERT INTO fact_arbitrage_opportunities VALUES "
        "('arb-card', ?, 'normal', 10.0, 15.0, 8.59, 78.16)",
        [latest],
    )
    for uuid in ("arb-card", "keep-staple", "keep-reserved", "drop-rank-1200"):
        conn.executemany(
            "INSERT INTO fact_card_features VALUES (?, 'normal', ?, 10.0)",
            [(uuid, old_90), (uuid, latest)],
        )
        conn.executemany(
            "INSERT INTO fact_training_dataset VALUES (?, 'normal', ?, 10.0, 5.0)",
            [(uuid, old_45), (uuid, latest)],
        )
        conn.executemany(
            "INSERT INTO fact_prices VALUES (?, 'paper', ?, 'retail', 'normal', ?, ?)",
            [
                (uuid, "tcgplayer", old_45, 9.0),
                (uuid, "tcgplayer", latest, 10.0),
                (uuid, "manapool", latest, 9.5),
            ],
        )
    conn.close()

    prune_db.create_production_snapshot()

    assert not temp_db.exists()
    assert prod_db.exists()

    out = duckdb.connect(str(prod_db), read_only=True)
    try:
        kept_uuids = {r[0] for r in out.execute("SELECT uuid FROM dim_cards").fetchall()}
        assert kept_uuids == {"arb-card", "keep-staple", "keep-reserved"}

        feat_dates = {r[0] for r in out.execute("SELECT DISTINCT price_date FROM fact_card_features").fetchall()}
        assert feat_dates == {latest}

        train_dates = {r[0] for r in out.execute("SELECT DISTINCT price_date FROM fact_training_dataset").fetchall()}
        assert train_dates == {latest}

        price_rows = out.execute(
            "SELECT uuid, CAST(vendor AS VARCHAR), price_date, price FROM fact_prices"
        ).fetchall()
        assert len(price_rows) == 3
        assert all(r[1] == "tcgplayer" and r[2] == latest and r[3] == pytest.approx(10.0) for r in price_rows)
    finally:
        out.close()


def test_run_pipeline_readiness_checks_and_dispatch(
    fixture_env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_path, model_path = fixture_env

    # Raw feeds check: missing and undersized
    monkeypatch.setattr(run_pipeline, "ALL_PRICES_JSON_PATH", tmp_path / "AllPrices.json")
    monkeypatch.setattr(run_pipeline, "ALL_PRICES_XZ_PATH", tmp_path / "AllPrices.json.xz")
    monkeypatch.setattr(run_pipeline, "CARDS_CSV_PATH", tmp_path / "cards.csv")
    assert run_pipeline.raw_feeds_ready() is False

    (tmp_path / "AllPrices.json.xz").write_bytes(b"small")
    (tmp_path / "cards.csv").write_text("uuid\n", encoding="utf-8")
    assert run_pipeline.raw_feeds_ready() is False

    # DB freshness check
    monkeypatch.setattr(run_pipeline, "DB_PATH", tmp_path / "missing.duckdb")
    assert run_pipeline.duckdb_tables_fresh() is False
    assert run_pipeline.feature_store_ready() is False

    monkeypatch.setattr(run_pipeline, "DB_PATH", db_path)
    assert run_pipeline.duckdb_tables_fresh(skip_freshness=False) is False
    assert run_pipeline.duckdb_tables_fresh(skip_freshness=True) is True
    assert run_pipeline.feature_store_ready() is True

    # Fresh today row passes temporal freshness check
    conn = duckdb.connect(str(db_path))
    conn.execute(
        "INSERT INTO fact_prices VALUES ('uuid-a', 'paper', 'tcgplayer', 'retail', 'normal', ?, 10.0)",
        [date.today()],
    )
    conn.close()
    assert run_pipeline.duckdb_tables_fresh(skip_freshness=False) is True

    # Model artifact check
    monkeypatch.setattr(run_pipeline, "MODEL_PATH", tmp_path / "missing.joblib")
    assert run_pipeline.model_artifact_ready() is False
    monkeypatch.setattr(run_pipeline, "MODEL_PATH", model_path)
    assert run_pipeline.model_artifact_ready() is True

    # CLI dispatch verification
    called: list[tuple[str, list | None]] = []
    monkeypatch.setattr(
        run_pipeline,
        "execute_module",
        lambda module_name, extra_args=None: called.append((module_name, extra_args)),
    )

    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--backtest-only", "--hurdle", "10.0"])
    run_pipeline.main()
    assert called == [("src.analytics.backtest", ["--hurdle", "10.0"])]

    called.clear()
    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--analytics-only", "--backtest"])
    run_pipeline.main()
    assert called == [
        ("src.analytics.build_features", None),
        ("src.analytics.train_forecast", None),
        ("src.analytics.backtest", ["--hurdle", "8.0"]),
    ]