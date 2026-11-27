"""
test/conftest.py
----------------
Shared deterministic DuckDB and model fixtures for API and analytics tests.
"""

from datetime import date
from pathlib import Path
from typing import NamedTuple
import duckdb
import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.isotonic import IsotonicRegression
from sklearn.tree import DecisionTreeRegressor

import src.api.main as api_main
from src.config import FEATURE_COLS
from src.etl.schema import PRICE_ENUM_DDL

FIXTURE_DATE = "2026-09-15"
SPLIT_DATE = "2026-09-10"
INT_FEATURES = ("is_foil", "is_reserved", "is_land", "is_creature", "rarity_score")


class CardFixtureSpec(NamedTuple):
    uuid: str
    name: str
    set_code: str
    price: float
    sma_ratio: float
    decay_3d: float
    q10: float
    q50: float
    q90: float
    target_7d: float


FIXTURE_CARDS: tuple[CardFixtureSpec, ...] = (
    CardFixtureSpec("uuid-a", "Alpha Winner", "TST", 10.00, 1.15, 0.25, -5.0, 50.0, 60.0, 55.0),
    CardFixtureSpec("uuid-b", "Falling Knife", "TST", 10.00, 1.12, -2.50, -5.0, 60.0, 65.0, -20.0),
    CardFixtureSpec("uuid-c", "Floor Breach", "TST", 10.00, 0.90, 0.00, -22.0, 60.0, 65.0, 5.0),
    CardFixtureSpec("uuid-d", "Dead Zone", "TST", 2.00, 1.05, 0.00, -5.0, 28.0, 32.0, 10.0),
    CardFixtureSpec("uuid-e", "Capital Cap", "TST", 60.00, 1.25, 0.25, -5.0, 50.0, 60.0, 30.0),
)


def _fit_tree(X_fit: pd.DataFrame, targets: list[float]) -> DecisionTreeRegressor:
    model = DecisionTreeRegressor(max_depth=4, random_state=42)
    model.fit(X_fit, np.asarray(targets, dtype=np.float64))
    return model


def build_fixture_model(model_path: Path, cards: tuple[CardFixtureSpec, ...]) -> None:
    X_fit = pd.DataFrame(0.0, index=range(len(cards)), columns=FEATURE_COLS)
    X_fit["sma_ratio"] = [card.sma_ratio for card in cards]
    for int_col in INT_FEATURES:
        X_fit[int_col] = 1 if int_col == "rarity_score" else 0

    q_models = {
        0.10: _fit_tree(X_fit, [card.q10 for card in cards]),
        0.50: _fit_tree(X_fit, [card.q50 for card in cards]),
        0.90: _fit_tree(X_fit, [card.q90 for card in cards]),
    }
    calibrator = IsotonicRegression(out_of_bounds="clip")
    calibrator.fit(
        np.array([0.0, 15.0, 30.0, 60.0]),
        np.array([0.05, 0.25, 0.70, 0.90]),
    )

    joblib.dump(
        {
            "quantile_models": q_models,
            "isotonic_calibrator": calibrator,
            "optimal_tau_buyer": 0.40,
            "feature_cols": list(FEATURE_COLS),
            "metrics": {
                "mae_pct": 4.0,
                "prob_threshold": 0.40,
                "tau_buyer_radar": 0.40,
                "split_date": SPLIT_DATE,
            },
        },
        model_path,
    )


def _create_fixture_schema(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(PRICE_ENUM_DDL)
    feature_cols_ddl = ", ".join(
        f"{col} {'INTEGER' if col in INT_FEATURES else 'DOUBLE'}" for col in FEATURE_COLS
    )
    conn.execute(
        f"""
        CREATE TABLE dim_cards (
            uuid VARCHAR,
            name VARCHAR,
            set_code VARCHAR,
            collector_number VARCHAR,
            rarity VARCHAR,
            edhrec_rank INTEGER,
            is_online_only BOOLEAN,
            is_reserved BOOLEAN,
            mana_value DOUBLE,
            card_type VARCHAR,
            original_release_date DATE
        );
        CREATE TABLE fact_prices (
            uuid VARCHAR,
            format price_format,
            vendor price_vendor,
            list_type price_list_type,
            finish price_finish,
            price_date DATE,
            price FLOAT
        );
        CREATE TABLE fact_card_features (
            uuid VARCHAR,
            vendor VARCHAR,
            finish VARCHAR,
            price_date DATE,
            current_price DOUBLE,
            sma_7 DOUBLE,
            sma_30 DOUBLE,
            {feature_cols_ddl}
        );
        CREATE TABLE fact_training_dataset (
            uuid VARCHAR,
            vendor VARCHAR,
            finish VARCHAR,
            price_date DATE,
            current_price DOUBLE,
            target_return_7d_pct DOUBLE
        );
        CREATE TABLE fact_arbitrage_opportunities (
            uuid VARCHAR,
            price_date DATE,
            finish VARCHAR,
            tcg_price DOUBLE,
            ck_price DOUBLE,
            price_spread DOUBLE,
            spread_pct DOUBLE
        );
        """
    )


def _feature_row_values(card: CardFixtureSpec) -> list[object]:
    values: list[object] = []
    for col in FEATURE_COLS:
        if col == "sma_ratio":
            values.append(card.sma_ratio)
        elif col == "price_decay_velocity_3d":
            values.append(card.decay_3d)
        elif col == "rarity_score":
            values.append(1)
        elif col in INT_FEATURES:
            values.append(0)
        else:
            values.append(0.0)
    return values


def _insert_fixture_rows(
    conn: duckdb.DuckDBPyConnection, cards: tuple[CardFixtureSpec, ...]
) -> None:
    feature_placeholders = ", ".join(["?"] * (7 + len(FEATURE_COLS)))
    for idx, card in enumerate(cards, start=1):
        conn.execute(
            "INSERT INTO dim_cards VALUES (?, ?, ?, ?, 'rare', ?, false, false, 2.0, 'Creature', ?)",
            [card.uuid, card.name, card.set_code, str(idx), 100 * idx, date(2020, 1, 1)],
        )
        conn.execute(
            "INSERT INTO fact_prices VALUES (?, 'paper', 'tcgplayer', 'retail', 'normal', ?, ?)",
            [card.uuid, FIXTURE_DATE, card.price],
        )
        conn.execute(
            f"INSERT INTO fact_card_features VALUES ({feature_placeholders})",
            [
                card.uuid,
                "consensus",
                "normal",
                FIXTURE_DATE,
                card.price,
                card.price,
                card.price,
                *_feature_row_values(card),
            ],
        )
        conn.execute(
            "INSERT INTO fact_training_dataset VALUES (?, 'consensus', 'normal', ?, ?, ?)",
            [card.uuid, FIXTURE_DATE, card.price, card.target_7d],
        )

    conn.execute(
        "INSERT INTO fact_prices VALUES "
        "('uuid-a', 'paper', 'cardkingdom', 'buylist', 'normal', ?, 15.00)",
        [FIXTURE_DATE],
    )
    conn.execute(
        """
        INSERT INTO fact_arbitrage_opportunities
        VALUES ('uuid-a', ?, 'normal', 10.00, 15.00, 8.59, 78.16)
        """,
        [FIXTURE_DATE],
    )


def build_fixture_db(db_path: Path, cards: tuple[CardFixtureSpec, ...] = FIXTURE_CARDS) -> None:
    conn = duckdb.connect(str(db_path))
    try:
        _create_fixture_schema(conn)
        _insert_fixture_rows(conn, cards)
    finally:
        conn.close()


@pytest.fixture()
def fixture_env(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "fixture.duckdb"
    model_path = tmp_path / "fixture_model.joblib"
    build_fixture_db(db_path, FIXTURE_CARDS)
    build_fixture_model(model_path, FIXTURE_CARDS)
    return db_path, model_path


@pytest.fixture()
def api_client(fixture_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
    db_path, model_path = fixture_env
    monkeypatch.setattr(api_main, "DB_PATH", db_path)
    monkeypatch.setattr(api_main, "MODEL_PATH", model_path)
    monkeypatch.setattr(api_main, "model_artifact", None)
    with TestClient(api_main.app) as client:
        yield client


@pytest.fixture()
def no_db_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api_main, "DB_PATH", tmp_path / "missing.duckdb")
    monkeypatch.setattr(api_main, "MODEL_PATH", tmp_path / "missing_model.joblib")
    monkeypatch.setattr(api_main, "model_artifact", None)
    with TestClient(api_main.app) as client:
        yield client


@pytest.fixture()
def no_model_client(
    fixture_env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_path, _ = fixture_env
    monkeypatch.setattr(api_main, "DB_PATH", db_path)
    monkeypatch.setattr(api_main, "MODEL_PATH", tmp_path / "missing_model.joblib")
    monkeypatch.setattr(api_main, "model_artifact", None)
    with TestClient(api_main.app) as client:
        yield client