"""
backend/tests/test_pipeline.py
-----------------------------
Deterministic tests for Hampel anomaly filtering, CLI pipeline dispatch,
and atomic raw-feed downloads.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

import run_pipeline
from tests.conftest import create_price_and_cards_tables, create_raw_price_table
from tiamat import download as download_raw
from tiamat.load import (
    _clean_price_anomalies,
    _iter_valid_price_rows,
    _merge_prior_history,
    load_dimension_cards,
)


def test_anomaly_filter_rejects_glitches_and_preserves_valid_moves():
    conn = duckdb.connect(":memory:")
    try:
        create_raw_price_table(conn)
        start = date(2026, 9, 1)
        rows = []
        # Downward crash glitch on day 5 ($10 -> $1 -> $10)
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 1.0, 10.0]):
            dt = start + timedelta(days=i)
            rows.append(("down-glitch", "tcgplayer", "retail", "normal", dt, p))
        # Single-day 4x spike reversion on day 5 ($10 -> $50 -> $10)
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 50.0, 10.0]):
            dt = start + timedelta(days=i)
            rows.append(("up-glitch", "tcgplayer", "retail", "normal", dt, p))
        # 7-day inclusive window: a downward glitch is replaced, with later lows retained
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 0.35, 0.35, 0.35]):
            dt = start + timedelta(days=i)
            rows.append(("sub-floor", "tcgplayer", "retail", "normal", dt, p))
        # Valid non-glitch upward move
        for i, p in enumerate([10.0, 10.0, 12.0]):
            dt = start + timedelta(days=i)
            rows.append(("valid-move", "tcgplayer", "retail", "normal", dt, p))
        # Non-core retail series bypass window cleaning (kept only for vendor counts)
        for i, p in enumerate([10.0, 10.0, 10.0, 10.0, 10.0, 1.0]):
            dt = start + timedelta(days=i)
            rows.append(("mp-passthrough", "manapool", "retail", "normal", dt, p))

        conn.executemany("INSERT INTO raw_fact_prices VALUES (?, ?, ?, ?, ?, ?)", rows)
        total_rows = _clean_price_anomalies(conn)
        assert total_rows == 32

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

        flagged = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'sub-floor' AND price_date = ?",
            [start + timedelta(days=6)],
        ).fetchone()[0]
        assert flagged == pytest.approx(10.0)

        sub_floor_recovered = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'sub-floor' AND price_date = ?",
            [start + timedelta(days=8)],
        ).fetchone()[0]
        assert sub_floor_recovered == pytest.approx(0.35)

        valid_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'valid-move' AND price_date = ?",
            [start + timedelta(days=2)],
        ).fetchone()[0]
        assert valid_p == pytest.approx(12.0)

        mp_p = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid = 'mp-passthrough' AND price_date = ?",
            [start + timedelta(days=5)],
        ).fetchone()[0]
        assert mp_p == pytest.approx(1.0)
    finally:
        conn.close()


def test_iter_valid_price_rows_filters_currency_vendor_and_invalid_prices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    feed = {
        "u1": {
            "paper": {
                "tcgplayer": {
                    "currency": "USD",
                    "retail": {
                        "normal": {
                            "2026-09-01": 10.5,
                            "2026-09-02": 0.0,
                            "2026-09-03": -1.0,
                            "2026-09-04": "bad",
                            "2026-09-05": float("nan"),
                        }
                    },
                },
                "cardmarket": {"currency": "EUR", "retail": {"normal": {"2026-09-01": 9.0}}},
            }
        }
    }
    monkeypatch.setattr("tiamat.load.stream_mtg_prices", lambda _path: iter(feed.items()))
    rows = list(_iter_valid_price_rows(tmp_path / "dummy.json.xz"))
    assert rows == [("u1", "tcgplayer", "retail", "normal", "2026-09-01", 10.5)]


def test_load_dimension_cards_deduplicates_and_defaults_set_code(tmp_path: Path):
    csv_path = tmp_path / "cards.csv"
    csv_path.write_text(
        "uuid,name,setCode,number,rarity,edhrecRank,isOnlineOnly\n"
        "u1,Alpha,,1,rare,120,false\n"
        "u1,,TST,1,rare,120,false\n"
        "u2,Online Card,TST,2,mythic,,true\n",
        encoding="utf-8",
    )
    conn = duckdb.connect(":memory:")
    try:
        load_dimension_cards(conn, csv_path)
        cols = {row[0] for row in conn.execute("DESCRIBE dim_cards").fetchall()}
        assert "edhrec_rank" not in cols
        rows = conn.execute(
            "SELECT uuid, name, set_code, is_online_only FROM dim_cards ORDER BY uuid"
        ).fetchall()
        assert rows == [
            ("u1", "Alpha", "UNK", False),
            ("u2", "Online Card", "TST", True),
        ]
    finally:
        conn.close()


def test_run_pipeline_cli_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "pipeline.duckdb"
    called: list[tuple[str, object]] = []

    monkeypatch.setattr(run_pipeline, "DB_PATH", db_path)
    monkeypatch.setattr(run_pipeline, "download_feeds", lambda: called.append(("download", None)))
    monkeypatch.setattr(
        run_pipeline,
        "build_analytical_features",
        lambda path: called.append(("features", path)),
    )
    monkeypatch.setattr(
        run_pipeline,
        "run_load_stages",
        lambda _conn, *, prev_db_path=None: called.append(("load", prev_db_path)),
    )
    monkeypatch.setattr(
        run_pipeline,
        "train_and_score",
        lambda path: called.append(("train_and_score", path)),
    )

    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--analytics-only"])
    run_pipeline.main()
    assert called == [("features", db_path), ("train_and_score", db_path)]

    called.clear()
    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--full-rebuild"])
    run_pipeline.main()
    assert called[0] == ("download", None)
    assert called[1] == ("load", None)
    assert called[2][0] == "train_and_score"
    assert called[2][1] != db_path
    assert db_path.exists()


def test_download_file_atomic_part_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    dest = tmp_path / "AllPrices.json.xz"

    class _FailingResponse:
        headers = {"content-length": "10"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int = 1024):
            yield b"partial"
            raise ConnectionError("stream interrupted")

    monkeypatch.setattr(download_raw.requests, "get", lambda *a, **kw: _FailingResponse())
    with pytest.raises(ConnectionError):
        download_raw._download_file("https://example.com/feed", dest, "AllPrices.json.xz")

    assert not dest.exists()
    assert not (tmp_path / "AllPrices.json.xz.part").exists()


def test_merge_prior_history_keeps_older_and_warmup_rows(tmp_path: Path):
    prev_db = tmp_path / "prev.duckdb"
    prev_conn = duckdb.connect(str(prev_db))
    try:
        create_price_and_cards_tables(prev_conn)
        prev_conn.execute("""
            INSERT INTO fact_prices VALUES
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-08-01', 5.0),
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-09-01', 9.0),
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-09-15', 14.0);
            """)
    finally:
        prev_conn.close()

    conn = duckdb.connect(":memory:")
    try:
        create_price_and_cards_tables(conn)
        conn.execute("""
            INSERT INTO fact_prices VALUES
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-09-01', 10.0),
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-09-15', 15.0),
                ('u1', 'tcgplayer', 'retail', 'normal', DATE '2026-09-16', 16.0);
            """)
        assert _merge_prior_history(conn, prev_db) == 2
        rows = conn.execute(
            "SELECT price_date, price FROM fact_prices ORDER BY price_date"
        ).fetchall()
        assert rows == [
            (date(2026, 8, 1), pytest.approx(5.0)),
            (date(2026, 9, 1), pytest.approx(9.0)),
            (date(2026, 9, 15), pytest.approx(15.0)),
            (date(2026, 9, 16), pytest.approx(16.0)),
        ]
    finally:
        conn.close()


def test_anomaly_filter_keeps_permanent_and_newest_spikes():
    conn = duckdb.connect(":memory:")
    try:
        create_raw_price_table(conn)
        start = date(2026, 9, 1)
        permanent = [10.0, 10.0, 10.0, 40.0, 40.0, 40.0]
        newest = [10.0, 10.0, 10.0, 10.0, 10.0, 50.0]
        rows = []
        for i, price in enumerate(permanent):
            rows.append(
                (
                    "permanent-spike",
                    "tcgplayer",
                    "retail",
                    "normal",
                    start + timedelta(days=i),
                    price,
                )
            )
        for i, price in enumerate(newest):
            rows.append(
                ("newest-spike", "tcgplayer", "retail", "normal", start + timedelta(days=i), price)
            )
        conn.executemany("INSERT INTO raw_fact_prices VALUES (?, ?, ?, ?, ?, ?)", rows)

        _clean_price_anomalies(conn)
        permanent_40 = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid='permanent-spike' AND price_date=?",
            [start + timedelta(days=3)],
        ).fetchone()
        newest_50 = conn.execute(
            "SELECT price FROM fact_prices WHERE uuid='newest-spike' AND price_date=?",
            [start + timedelta(days=5)],
        ).fetchone()
        assert permanent_40[0] == pytest.approx(40.0)
        assert newest_50[0] == pytest.approx(50.0)
    finally:
        conn.close()
