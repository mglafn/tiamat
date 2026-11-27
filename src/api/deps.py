"""
src/api/deps.py
---------------
Database connection dependency, startup lifespan, and runtime state lookup.
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import duckdb
from fastapi import FastAPI

from src.analytics.inference import load_forecast_bundle
from src.api.errors import DatabaseUnavailableError
from src.cli.console import print_banner, print_msg, render_summary_table
from src.config import DB_PATH, MODEL_PATH

logger = logging.getLogger("uvicorn.error")

_fallback_model_artifact: Any = None


def _runtime_attr(name: str, default: Any) -> Any:
    """Read patched test attributes from src.api.main (TODO(app.state): replace in K-1)."""
    api_main = sys.modules.get("src.api.main")
    return getattr(api_main, name, default) if api_main is not None else default


def get_db_path() -> Path:
    return _runtime_attr("DB_PATH", DB_PATH)


def get_model_path() -> Path:
    return _runtime_attr("MODEL_PATH", MODEL_PATH)


def get_model_artifact() -> Any:
    if "src.api.main" in sys.modules:
        return _runtime_attr("model_artifact", None)
    return _fallback_model_artifact


def set_model_artifact(artifact: Any) -> None:
    global _fallback_model_artifact
    _fallback_model_artifact = artifact
    api_main = sys.modules.get("src.api.main")
    if api_main is not None:
        api_main.model_artifact = artifact


def _render_startup_diagnostics(tau: float, mae: float) -> None:
    render_summary_table(
        "[bold green]Predictive Subsystem Ready for Inference[/bold green]",
        columns=[
            ("Subsystem Artifact", {"style": "bold white"}),
            ("Calibration Metric", {"justify": "right", "style": "cyan"}),
            ("Online Status", {"justify": "right", "style": "bold green"}),
        ],
        rows=[
            (
                "Multi-Quantile Engine (XGBoost q10/q50/q90)",
                f"Median q50 MAE = {mae:.3f}%",
                "ONLINE",
            ),
            (
                "Buyer Radar Calibrator (Isotonic q90)",
                f"Alert Threshold τ_buyer = {tau:.4f}",
                "CALIBRATED",
            ),
            (
                "DuckDB Columnar Physical Layout",
                "ENUM Dictionary Types + Min-Max Zonemaps",
                "READ_ONLY ASOF",
            ),
        ],
    )
    print_msg("")


def _load_startup_model(model_path: Path) -> None:
    if not model_path.exists():
        logger.warning("Model artifact not found at %s", model_path)
        print_msg(
            f"[bold yellow]⚠ Warning:[/bold yellow] Model artifact not found at {model_path}."
        )
        return

    try:
        logger.info("Deserializing XGBoost model artifact...")
        bundle = load_forecast_bundle(model_path)
        set_model_artifact(bundle)
        tau = bundle.tau_buyer_radar
        mae = bundle.mae_pct
        _render_startup_diagnostics(tau, mae)
        logger.info("XGBoost model successfully loaded! (tau=%.4f, MAE=%.3f%%)", tau, mae)
    except Exception as exc:
        logger.error("Error loading model artifact: %s", exc, exc_info=True)
        print_msg(f"[bold red]✖ Error loading model artifact:[/bold red] {exc}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_path = get_db_path()
    model_path = get_model_path()

    print_banner(
        "FastAPI Microservice Engine",
        "Vectorized DuckDB OLAP • Asymmetric CQR Forecaster • Spatial Order Book",
        [
            f"[dim cyan]DB Path: {db_path.name}[/dim cyan]",
            f"[dim yellow]Model: {model_path.name}[/dim yellow]  [bold green][Active][/bold green]",
        ],
        brand="TIAMAT QUANT INTERFACE",
    )
    _load_startup_model(model_path)
    yield


def get_db():
    db_path = get_db_path()
    if not db_path.exists():
        raise DatabaseUnavailableError("Database file missing. Run ETL pipeline first.")
    try:
        conn = duckdb.connect(str(db_path), read_only=True)
    except Exception as exc:
        raise DatabaseUnavailableError(f"Database unavailable or locked: {exc}") from exc
    try:
        yield conn
    finally:
        conn.close()
