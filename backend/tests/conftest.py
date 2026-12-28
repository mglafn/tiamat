"""
backend/tests/conftest.py
-------------------------
Shared DuckDB schema helpers and deterministic fixtures for API, ML, and ETL tests.
"""

import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

import duckdb
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.tree import DecisionTreeClassifier

from tiamat.api import app
from tiamat.config import (
    F_BETA_WEIGHT,
    FEATURE_COLS,
    FEATURE_SPECS,
    LIFT_BUCKETS,
    PRICE_ENUM_DDL,
    SPIKE_RETURN_PCT,
)
from tiamat.metrics import (
    compute_calibration_bins,
    compute_lift_buckets,
    compute_ranking_metrics,
    extract_feature_importances,
    summarize_entry_price_tiers,
    summarize_fee_presets,
)
from tiamat.model import ModelMetadata, score_latest_snapshot

FIXTURE_DATE = "2026-09-15"
SPLIT_DATE = "2026-09-10"
INT_FEATURES = frozenset(spec.name for spec in FEATURE_SPECS if spec.dtype is int)


def create_raw_price_table(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(PRICE_ENUM_DDL)
    conn.execute("""
        CREATE TABLE raw_fact_prices (
            uuid VARCHAR,
            vendor price_vendor,
            list_type price_list_type,
            finish price_finish,
            price_date DATE,
            price FLOAT
        );
        """)


def create_price_and_cards_tables(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(PRICE_ENUM_DDL)
    conn.execute("""
        CREATE TABLE fact_prices (
            uuid VARCHAR,
            vendor price_vendor,
            list_type price_list_type,
            finish price_finish,
            price_date DATE,
            price FLOAT
        );
        CREATE TABLE dim_cards (
            uuid VARCHAR,
            name VARCHAR,
            set_code VARCHAR,
            collector_number VARCHAR,
            rarity VARCHAR,
            is_online_only BOOLEAN
        );
        """)


def create_feature_and_training_tables(conn: duckdb.DuckDBPyConnection) -> None:
    feature_ddl = ", ".join(
        f"{col} {'INTEGER' if col in INT_FEATURES else 'DOUBLE'}" for col in FEATURE_COLS
    )
    conn.execute(f"""
        CREATE TABLE fact_card_features (
            uuid VARCHAR,
            finish price_finish,
            price_date DATE,
            current_price FLOAT,
            sma_7 DOUBLE,
            {feature_ddl}
        );
        CREATE TABLE fact_training_dataset (
            uuid VARCHAR,
            finish price_finish,
            price_date DATE,
            target_date DATE,
            current_price FLOAT,
            future_price DOUBLE,
            target_return_7d_pct DOUBLE
        );
        """)


class CardFixtureSpec(NamedTuple):
    uuid: str
    name: str
    set_code: str
    rarity: str
    price: float
    sma_ratio: float
    slope_3d: float
    target_7d: float


FIXTURE_CARDS: tuple[CardFixtureSpec, ...] = (
    CardFixtureSpec("uuid-a", "Alpha Winner", "TST", "rare", 10.00, 1.15, 0.25, 55.0),
    CardFixtureSpec("uuid-b", "Drop Card", "TST", "rare", 10.00, 1.12, -2.50, -20.0),
    CardFixtureSpec("uuid-c", "Volatile Dip", "TST", "special", 10.00, 0.90, 0.00, 5.0),
    CardFixtureSpec("uuid-d", "Low Price", "TST", "common", 2.00, 1.05, 0.00, 10.0),
    CardFixtureSpec("uuid-e", "High Price", "TST", "mythic", 60.00, 1.25, 0.25, 30.0),
)


def build_fixture_classifier(
    cards: tuple[CardFixtureSpec, ...],
) -> tuple[DecisionTreeClassifier, ModelMetadata]:
    X_fit = pd.DataFrame(0.0, index=range(len(cards)), columns=FEATURE_COLS)
    X_fit["sma_ratio"] = [card.sma_ratio for card in cards]
    for int_col in INT_FEATURES:
        X_fit[int_col] = 0

    clf = DecisionTreeClassifier(max_depth=4, random_state=42)
    returns = np.asarray([card.target_7d for card in cards], dtype=float)
    y_bin = (returns >= SPIKE_RETURN_PCT).astype(int)
    clf.fit(X_fit, y_bin)
    probs = clf.predict_proba(X_fit)[:, 1]
    dates = np.asarray([FIXTURE_DATE] * len(cards))
    entry = np.asarray([card.price for card in cards], dtype=float)
    future = np.round(entry * (1.0 + returns / 100.0), 2)
    flagged = probs >= 0.40
    cal_bins, brier, bss, ece = compute_calibration_bins(y_bin, probs)
    ranking = compute_ranking_metrics(y_bin, probs, dates)

    metadata = ModelMetadata(
        trained_at="2026-09-15T00:00:00+00:00",
        spike_return_pct=SPIKE_RETURN_PCT,
        spike_prob_threshold=0.40,
        f_beta_weight=F_BETA_WEIGHT,
        train_date_range=["2026-09-01", "2026-09-05"],
        val_date_range=["2026-09-06", "2026-09-09"],
        test_date_range=[SPLIT_DATE, FIXTURE_DATE],
        serving_train_date_range=["2026-09-01", FIXTURE_DATE],
        train_rows=len(cards),
        val_rows=len(cards),
        test_rows=len(cards),
        serving_train_rows=len(cards) * 2,
        spike_base_rate_pct=40.0,
        spike_precision_pct=100.0,
        spike_recall_pct=100.0,
        f_beta_score=1.0,
        flagged_count=int(flagged.sum()),
        brier_score=brier,
        brier_skill_score=bss,
        ece_pct=ece,
        metrics=ranking,
        baselines={"raw_vol_14d": ranking, "xgb_vol_only": ranking},
        feature_importances=extract_feature_importances(clf, FEATURE_COLS),
        lift_buckets=compute_lift_buckets(returns, probs, SPIKE_RETURN_PCT, LIFT_BUCKETS),
        calibration_bins=cal_bins,
        fee_presets=summarize_fee_presets(entry[flagged], future[flagged]),
        entry_price_tiers=summarize_entry_price_tiers(entry[flagged], future[flagged]),
    )
    return clf, metadata


def _feature_row_values(card: CardFixtureSpec) -> list[object]:
    values: list[object] = []
    for col in FEATURE_COLS:
        if col == "sma_ratio":
            values.append(card.sma_ratio)
        elif col == "slope_3obs_pct_per_day":
            values.append(card.slope_3d)
        elif col in INT_FEATURES:
            values.append(0)
        else:
            values.append(0.0)
    return values


def _insert_fixture_rows(
    conn: duckdb.DuckDBPyConnection, cards: tuple[CardFixtureSpec, ...]
) -> None:
    feature_placeholders = ", ".join(["?"] * (5 + len(FEATURE_COLS)))
    target_date = date.fromisoformat(FIXTURE_DATE) + timedelta(days=7)
    for idx, card in enumerate(cards, start=1):
        conn.execute(
            "INSERT INTO dim_cards VALUES (?, ?, ?, ?, ?, false)",
            [card.uuid, card.name, card.set_code, str(idx), card.rarity],
        )
        conn.execute(
            "INSERT INTO fact_prices VALUES (?, 'tcgplayer', 'retail', 'normal', ?, ?)",
            [card.uuid, FIXTURE_DATE, card.price],
        )
        conn.execute(
            f"INSERT INTO fact_card_features VALUES ({feature_placeholders})",
            [
                card.uuid,
                "normal",
                FIXTURE_DATE,
                card.price,
                card.price,
                *_feature_row_values(card),
            ],
        )
        future_price = round(card.price * (1.0 + card.target_7d / 100.0), 2)
        conn.execute(
            "INSERT INTO fact_training_dataset VALUES (?, 'normal', ?, ?, ?, ?, ?)",
            [card.uuid, FIXTURE_DATE, target_date, card.price, future_price, card.target_7d],
        )


def build_fixture_db(db_path: Path, cards: tuple[CardFixtureSpec, ...] = FIXTURE_CARDS) -> None:
    conn = duckdb.connect(str(db_path))
    try:
        create_price_and_cards_tables(conn)
        create_feature_and_training_tables(conn)
        _insert_fixture_rows(conn, cards)
    finally:
        conn.close()


@pytest.fixture()
def fixture_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "fixture.duckdb"
    build_fixture_db(db_path, FIXTURE_CARDS)
    clf, metadata = build_fixture_classifier(FIXTURE_CARDS)
    score_latest_snapshot(db_path, clf, metadata)
    return db_path


def _app_client(db_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(app.state, "db_path", db_path, raising=False)
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def api_client(fixture_db: Path, monkeypatch: pytest.MonkeyPatch):
    yield from _app_client(fixture_db, monkeypatch)


@pytest.fixture()
def no_db_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    yield from _app_client(tmp_path / "missing.duckdb", monkeypatch)


@pytest.fixture()
def no_model_client(fixture_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "no_model.duckdb"
    shutil.copy2(fixture_db, db_path)
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute("DROP TABLE dim_model_metadata")
    finally:
        conn.close()
    yield from _app_client(db_path, monkeypatch)


@pytest.fixture()
def no_forecast_client(fixture_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "no_forecasts.duckdb"
    shutil.copy2(fixture_db, db_path)
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute("DROP TABLE fact_forecasts")
    finally:
        conn.close()
    yield from _app_client(db_path, monkeypatch)
