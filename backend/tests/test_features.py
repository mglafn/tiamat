"""
backend/tests/test_features.py
--------------------------------------------
Deterministic fixture-DB characterization tests for build_analytical_features().
"""

from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

from tests.conftest import create_price_and_cards_tables
from tiamat.config import FEATURE_COLS
from tiamat.features import build_analytical_features


def _insert_price_series(
    conn: duckdb.DuckDBPyConnection,
    uuid: str,
    prices: list[float],
    start: date,
    finish: str = "normal",
) -> None:
    rows = [
        (uuid, "tcgplayer", "retail", finish, start + timedelta(days=i), p)
        for i, p in enumerate(prices)
    ]
    conn.executemany("INSERT INTO fact_prices VALUES (?, ?, ?, ?, ?, ?)", rows)


@pytest.fixture(scope="module")
def built_features_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    db_path = tmp_path_factory.mktemp("features_fixture") / "features_fixture.duckdb"
    conn = duckdb.connect(str(db_path))
    create_price_and_cards_tables(conn)

    conn.execute(
        "INSERT INTO dim_cards VALUES "
        "('flat-card', 'Flat Staple', 'TST', '1', 'rare', false), "
        "('unranked-card', 'Unranked', 'TST', '2', 'common', false)"
    )

    start = date(2026, 9, 1)
    _insert_price_series(conn, "flat-card", [10.0] * 18, start)
    _insert_price_series(conn, "unranked-card", [5.0] * 2, start)
    conn.execute(
        "INSERT INTO fact_prices VALUES "
        "('flat-card', 'cardkingdom', 'buylist', 'normal', ?, 15.00)",
        [start + timedelta(days=17)],
    )
    conn.execute(
        "INSERT INTO fact_prices VALUES ('flat-card', 'cardsphere', 'retail', 'normal', ?, 6.00)",
        [start + timedelta(days=17)],
    )
    conn.close()

    build_analytical_features(db_path=db_path)
    return db_path


@pytest.fixture()
def db_conn(built_features_db: Path):
    conn = duckdb.connect(str(built_features_db), read_only=True)
    try:
        yield conn
    finally:
        conn.close()


def test_feature_store_contains_all_model_columns_and_excludes_leaked_rank(
    db_conn: duckdb.DuckDBPyConnection,
):
    cols = {row[0] for row in db_conn.execute("DESCRIBE fact_card_features").fetchall()}
    assert len(FEATURE_COLS) == 10
    assert set(FEATURE_COLS).issubset(cols)
    assert "has_buylist" not in cols
    assert "edhrec_rank" not in cols
    assert "sma_30" not in cols


def test_feature_store_isolates_tcgplayer_retail(db_conn: duckdb.DuckDBPyConnection):
    current_price, vs_sma7 = db_conn.execute("""
        SELECT current_price, price_vs_sma7_pct
        FROM fact_card_features
        WHERE uuid = 'flat-card' AND price_date = DATE '2026-09-18'
        """).fetchone()
    assert current_price == pytest.approx(10.0)
    assert vs_sma7 == pytest.approx(0.0)


def test_training_dataset_forward_target_return(db_conn: duckdb.DuckDBPyConnection):
    future_price, flat_target = db_conn.execute("""
        SELECT future_price, target_return_7d_pct
        FROM fact_training_dataset
        WHERE uuid = 'flat-card' AND price_date = DATE '2026-09-01'
        """).fetchone()
    assert future_price == pytest.approx(10.0)
    assert flat_target == pytest.approx(0.0)


def test_bid_ask_spread_ratio_avoids_synthetic_jumps(db_conn: duckdb.DuckDBPyConnection):
    before_buylist = db_conn.execute("""
        SELECT bid_ask_spread_ratio, spread_velocity_7d
        FROM fact_card_features
        WHERE uuid = 'flat-card' AND price_date = DATE '2026-09-17'
        """).fetchone()
    assert before_buylist == (None, None)

    on_buylist = db_conn.execute("""
        SELECT bid_ask_spread_ratio, spread_velocity_7d
        FROM fact_card_features
        WHERE uuid = 'flat-card' AND price_date = DATE '2026-09-18'
        """).fetchone()
    assert on_buylist[0] == pytest.approx(-0.5)
    assert on_buylist[1] == pytest.approx(0.0)


def test_day_one_returns_are_zero_and_sparse_dates_are_gap_normalized(
    tmp_path: Path,
):
    db_path = tmp_path / "sparse_features.duckdb"
    conn = duckdb.connect(str(db_path))
    try:
        create_price_and_cards_tables(conn)
        conn.execute("""
            INSERT INTO dim_cards VALUES
                ('sparse-card', 'Sparse', 'TST', '1', 'mythic', false),
                ('online-card', 'Online', 'TST', '2', 'rare', true),
                ('foil-card', 'Foil', 'TST', '3', 'uncommon', false),
                ('day8-card', 'Day8', 'TST', '4', 'rare', false),
                ('day9-card', 'Day9', 'TST', '5', 'rare', false),
                ('special-card', 'Special', 'TST', '6', 'special', false);
            """)
        conn.executemany(
            "INSERT INTO fact_prices VALUES (?, 'tcgplayer', 'retail', ?, ?, ?)",
            [
                ("sparse-card", "normal", date(2026, 9, 1), 10.0),
                ("sparse-card", "normal", date(2026, 9, 5), 14.0),
                ("sparse-card", "normal", date(2026, 9, 7), 14.0),
                ("sparse-card", "normal", date(2026, 9, 11), 16.0),
                ("online-card", "normal", date(2026, 9, 1), 10.0),
                ("foil-card", "foil", date(2026, 9, 1), 5.0),
                ("day8-card", "normal", date(2026, 9, 1), 10.0),
                ("day8-card", "normal", date(2026, 9, 9), 12.0),
                ("day9-card", "normal", date(2026, 9, 1), 10.0),
                ("day9-card", "normal", date(2026, 9, 10), 15.0),
                ("special-card", "normal", date(2026, 9, 1), 5.0),
            ],
        )
    finally:
        conn.close()

    build_analytical_features(db_path=db_path)

    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        day1 = conn.execute(
            """
            SELECT daily_return_pct, volatility_14d, slope_3obs_pct_per_day
            FROM fact_card_features
            WHERE uuid = 'sparse-card' AND price_date = DATE '2026-09-01'
            """
        ).fetchone()
        assert day1 == (pytest.approx(0.0), pytest.approx(0.0), pytest.approx(0.0))

        day4_ret = conn.execute(
            "SELECT daily_return_pct FROM fact_card_features "
            "WHERE uuid = 'sparse-card' AND price_date = DATE '2026-09-05'"
        ).fetchone()[0]
        assert day4_ret == pytest.approx(10.0)

        day10_slope = conn.execute(
            "SELECT slope_3obs_pct_per_day FROM fact_card_features "
            "WHERE uuid = 'sparse-card' AND price_date = DATE '2026-09-11'"
        ).fetchone()[0]
        assert day10_slope == pytest.approx(6.0)

        online_count = conn.execute(
            "SELECT COUNT(*) FROM fact_card_features WHERE uuid = 'online-card'"
        ).fetchone()[0]
        assert online_count == 0

        is_foil, rarity_score = conn.execute(
            "SELECT is_foil, rarity_score FROM fact_card_features WHERE uuid = 'foil-card'"
        ).fetchone()
        assert (is_foil, rarity_score) == (1, 2)

        special_score = conn.execute(
            "SELECT rarity_score FROM fact_card_features WHERE uuid = 'special-card'"
        ).fetchone()[0]
        assert special_score == 0

        day8_row = conn.execute(
            "SELECT target_date, target_return_7d_pct FROM fact_training_dataset "
            "WHERE uuid = 'day8-card'"
        ).fetchone()
        assert day8_row == (date(2026, 9, 9), pytest.approx(20.0))

        day9_count = conn.execute(
            "SELECT COUNT(*) FROM fact_training_dataset WHERE uuid = 'day9-card'"
        ).fetchone()[0]
        assert day9_count == 0
    finally:
        conn.close()
