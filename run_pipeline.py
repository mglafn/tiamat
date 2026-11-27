"""
run_pipeline.py
---------------
Unified CLI pipeline orchestrator for raw ingestion, DuckDB loading,
feature building, model training, and holdout backtesting.
"""

import argparse
import datetime
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional, Sequence

from src.analytics.inference import load_forecast_bundle
from src.cli.console import (
    Panel,
    Text,
    box,
    console,
    print_banner,
    print_msg,
    render_summary_table,
    timed,
)
from src.config import (
    ALL_PRICES_JSON_PATH,
    ALL_PRICES_XZ_PATH,
    ARBITRAGE_CONFIG,
    BASE_DIR,
    CARDS_CSV_PATH,
    DB_PATH,
    MODEL_CONFIG,
    MODEL_PATH,
    resolve_raw_prices_path,
)
from src.etl.db import read_only_connection


class CheckResult(NamedTuple):
    substep: str
    passed: bool
    message: str = ""


@dataclass(frozen=True)
class PipelineStage:
    step_num: str
    title: str
    module: str
    is_fresh: Callable[[], bool]
    skip_msg: str
    extra_args: Optional[list[str]] = None
    force_run: bool = False


def log_step(title: str, step_num: str = "") -> None:
    t = Text()
    if step_num:
        t.append(f"[{step_num}] ", style="bold cyan")
    t.append(title.upper(), style="bold white")
    console.print(Panel(t, box=box.ROUNDED, border_style="cyan", padding=(0, 1)))


def log_status(substep: str, passed: bool, message: str = "") -> None:
    status_text = Text(
        " PASSED " if passed else " REBUILD ",
        style="bold black on green" if passed else "bold white on red",
    )
    msg_text = f" [dim]({message})[/dim]" if message else ""
    console.print(f"  {status_text} [bold white]{substep}[/bold white]{msg_text}")


def _emit_check(result: CheckResult) -> bool:
    log_status(result.substep, result.passed, result.message)
    return result.passed


def raw_feeds_ready() -> bool:
    """Verify raw MTGJSON JSON/CSV downloads exist and meet the minimum size threshold."""
    target = resolve_raw_prices_path(ALL_PRICES_XZ_PATH, ALL_PRICES_JSON_PATH)
    if not target.exists() or not CARDS_CSV_PATH.exists():
        return _emit_check(
            CheckResult(
                "Raw data feeds presence", False, "Missing AllPrices.json(.xz) or cards.csv"
            )
        )
    file_size_mb = target.stat().st_size / (1024 * 1024)
    min_mb = ARBITRAGE_CONFIG["MIN_RAW_FEED_MB"]
    if file_size_mb < min_mb:
        return _emit_check(
            CheckResult(
                f"Raw file payload (>{min_mb:.0f}MB)", False, f"{file_size_mb:.1f} MB found"
            )
        )
    return _emit_check(
        CheckResult(
            "Raw data feeds presence", True, f"Payload: {file_size_mb:.1f} MB | CSV present"
        )
    )


def _normalize_date(raw_date: object) -> datetime.date:
    if isinstance(raw_date, str):
        return datetime.datetime.strptime(raw_date, "%Y-%m-%d").date()
    if isinstance(raw_date, datetime.datetime):
        return raw_date.date()
    return raw_date  # type: ignore[return-value]


def duckdb_tables_fresh(skip_freshness: bool = False) -> bool:
    if not DB_PATH.exists():
        return _emit_check(CheckResult("DuckDB file existence", False, "mtg_prices.duckdb missing"))
    try:
        with read_only_connection(DB_PATH) as conn:
            tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
            if "fact_prices" not in tables or "dim_cards" not in tables:
                return _emit_check(
                    CheckResult(
                        "Primary schema validation", False, "fact_prices or dim_cards missing"
                    )
                )
            count = conn.execute("SELECT COUNT(*) FROM fact_prices").fetchone()[0]
            dim_count = conn.execute("SELECT COUNT(*) FROM dim_cards").fetchone()[0]
            if count == 0 or dim_count == 0:
                return _emit_check(
                    CheckResult("Table row count (>0)", False, "Zero records in database")
                )
            max_date_res = conn.execute("SELECT MAX(price_date) FROM fact_prices").fetchone()[0]
    except Exception as exc:
        return _emit_check(CheckResult("Database integrity check", False, str(exc)))

    if max_date_res is None:
        return _emit_check(CheckResult("Price data temporal freshness", False, "No dates recorded"))

    max_date = _normalize_date(max_date_res)
    max_lag = ARBITRAGE_CONFIG["DATA_FRESHNESS_MAX_DAYS"]
    if not skip_freshness:
        days_lag = (datetime.date.today() - max_date).days
        if days_lag > max_lag:
            return _emit_check(
                CheckResult(
                    f"Temporal freshness (<={max_lag}d)",
                    False,
                    f"{days_lag} days lag (Latest: {max_date})",
                )
            )
        log_status(f"Temporal freshness (<={max_lag}d)", True, f"Latest: {max_date}")
    else:
        log_status(f"Temporal freshness (<={max_lag}d)", True, f"Bypassed (Latest: {max_date})")

    return _emit_check(
        CheckResult("Fact & Dimension tables", True, f"Prices: {count:,} | Catalog: {dim_count:,}")
    )


def feature_store_ready() -> bool:
    if not DB_PATH.exists():
        return _emit_check(CheckResult("Feature tables check", False, "Database missing"))
    try:
        with read_only_connection(DB_PATH) as conn:
            tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
            required_tables = (
                "fact_card_features",
                "fact_training_dataset",
                "fact_arbitrage_opportunities",
            )
            missing = [t for t in required_tables if t not in tables]
            if missing:
                return _emit_check(
                    CheckResult("Analytical feature schema", False, f"Missing: {missing}")
                )
            train_count = conn.execute("SELECT COUNT(*) FROM fact_training_dataset").fetchone()[0]
            arb_count = conn.execute(
                "SELECT COUNT(*) FROM fact_arbitrage_opportunities"
            ).fetchone()[0]
    except Exception as exc:
        return _emit_check(CheckResult("Feature tables check", False, str(exc)))

    if train_count == 0:
        return _emit_check(
            CheckResult("Feature dataset populated", False, "Zero labeled training rows")
        )
    return _emit_check(
        CheckResult(
            "Feature store & spread tables",
            True,
            f"Train set: {train_count:,} | Spreads: {arb_count:,}",
        )
    )


def model_artifact_ready() -> bool:
    if not MODEL_PATH.exists():
        return _emit_check(
            CheckResult("Model artifact file", False, "xgboost_forecast.joblib missing")
        )
    try:
        bundle = load_forecast_bundle(MODEL_PATH)
    except Exception as exc:
        return _emit_check(CheckResult("Model artifact load", False, str(exc)))

    if not bundle.quantile_models:
        return _emit_check(
            CheckResult("Model artifact schema", False, "Invalid artifact structure")
        )
    detail = f"MAE: {bundle.mae_pct:.2f}% | tau_buyer: {bundle.tau_buyer_radar:.3f}"
    return _emit_check(CheckResult("Model artifact integrity", True, detail))


def execute_module(module_name: str, extra_args: Optional[Sequence[str]] = None) -> None:
    with timed() as elapsed:
        cmd = [sys.executable, "-m", module_name, *(extra_args or ())]
        subprocess.run(cmd, cwd=str(BASE_DIR), check=True)
    print_msg(
        f"  [bold green]✓[/bold green] Finished [cyan]{module_name}[/cyan] "
        f"in [bold cyan]{elapsed():.2f}s[/bold cyan]\n"
    )


def print_header() -> None:
    print_banner(
        "Unified Pipeline Orchestrator",
        "Automated Data Ingestion • Feature Generation • Model Training • Backtest",
        [
            f"[dim white]Platform: {sys.platform}[/dim white]",
            "Orchestrator: [bold green]Active[/bold green]",
        ],
        brand="TIAMAT QUANT ARBITRAGE TERMINAL",
    )


def print_completion() -> None:
    render_summary_table(
        "[bold green]PIPELINE EXECUTION COMPLETE[/bold green]",
        columns=[
            ("Subsystem Service", {"style": "bold white", "ratio": 2}),
            ("Terminal CLI Command", {"style": "bold cyan", "ratio": 3}),
            ("Operational Function", {"style": "dim", "ratio": 3}),
        ],
        rows=[
            ("Start Analytics API", "python -m src.api.main", "FastAPI Microservice (Port 8000)"),
            ("Start Terminal UI", "npm run dev", "Next.js Web Client (Port 3000)"),
            (
                "Run Market Scanner",
                "python -m src.analytics.scan_market",
                "Live CLI Arbitrage & Alpha Scanner",
            ),
            (
                "Execute Out-of-Time Backtest",
                "python -m src.analytics.backtest",
                "Scorecard & Loss Shield Evaluation",
            ),
        ],
    )


def select_stages(args: argparse.Namespace) -> list[PipelineStage]:
    stages: list[PipelineStage] = []
    if args.backtest_only:
        stages.append(
            PipelineStage(
                step_num="STEP E",
                title="Quantitative Backtest",
                module="src.analytics.backtest",
                is_fresh=lambda: False,
                skip_msg="",
                extra_args=["--hurdle", str(args.hurdle)],
                force_run=True,
            )
        )
        return stages

    if not (args.analytics_only or args.build_only or args.train_only):
        stages.extend(
            [
                PipelineStage(
                    step_num="STEP A",
                    title="Raw Feed Download",
                    module="src.etl.download_raw",
                    is_fresh=raw_feeds_ready,
                    skip_msg="Raw data up to date. Skipping step.",
                    force_run=args.force,
                ),
                PipelineStage(
                    step_num="STEP B",
                    title="DuckDB Ingestion & Hampel MAD Filter",
                    module="src.etl.load_duckdb",
                    is_fresh=lambda: duckdb_tables_fresh(skip_freshness=args.skip_freshness),
                    skip_msg="DuckDB fact/dim tables up to date. Skipping step.",
                    force_run=args.force,
                ),
            ]
        )

    if not args.train_only:
        stages.append(
            PipelineStage(
                step_num="STEP C",
                title="Feature Store & Temporal ASOF Assembly",
                module="src.analytics.build_features",
                is_fresh=feature_store_ready,
                skip_msg="Feature store up to date. Skipping step.",
                force_run=args.force or args.analytics_only or args.build_only,
            )
        )

    if not args.build_only:
        stages.append(
            PipelineStage(
                step_num="STEP D",
                title="Model Training & Quantile Calibration",
                module="src.analytics.train_forecast",
                is_fresh=model_artifact_ready,
                skip_msg="Model artifact up to date. Skipping step.",
                force_run=args.force or args.analytics_only or args.train_only,
            )
        )

    if args.backtest:
        stages.append(
            PipelineStage(
                step_num="STEP E",
                title="Quantitative Backtest",
                module="src.analytics.backtest",
                is_fresh=lambda: False,
                skip_msg="",
                extra_args=["--hurdle", str(args.hurdle)],
                force_run=True,
            )
        )
    return stages


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Unified pipeline runner for secondary pricing ETL and forecasting pipeline"
    )
    parser.add_argument(
        "--force", "-f", action="store_true", help="Force re-run of all pipeline stages"
    )
    parser.add_argument(
        "--analytics-only",
        "-a",
        action="store_true",
        help="Skip raw ETL; run feature build and model training",
    )
    parser.add_argument(
        "--build-only", action="store_true", help="Only run SQL feature engineering"
    )
    parser.add_argument("--train-only", action="store_true", help="Only run model training")
    parser.add_argument("--backtest", "-b", action="store_true", help="Run backtest after training")
    parser.add_argument("--backtest-only", action="store_true", help="Only run the backtest engine")
    parser.add_argument(
        "--hurdle",
        type=float,
        default=MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"],
        help="Backtest minimum net ROI %% hurdle",
    )
    parser.add_argument(
        "--skip-freshness", action="store_true", help="Allow stale data older than 3 days"
    )
    args = parser.parse_args()

    print_header()
    if args.analytics_only or args.build_only or args.train_only:
        if not args.backtest_only:
            print_msg("  [dim yellow]●[/dim yellow] Skipping Raw ETL stages.\n")

    for stage in select_stages(args):
        log_step(stage.title, stage.step_num)
        if stage.force_run or not stage.is_fresh():
            execute_module(stage.module, stage.extra_args)
        else:
            print_msg(f"  [dim green]●[/dim green] {stage.skip_msg}\n")

    if not args.backtest_only:
        print_completion()


if __name__ == "__main__":
    main()
