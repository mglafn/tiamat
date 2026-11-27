"""
src/analytics/train_forecast.py
--------------------------------
Dual-Persona Multi-Quantile XGBoost Predictive Engine.
Simultaneously estimates 10th, 50th, and 90th conditional quantiles with
Isotonic F2.0 calibration for the Buyer Radar, configured via src.config.
"""

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import mean_absolute_error, precision_recall_curve

from src.analytics.inference import ForecastBundle, fill_feature_defaults, predict_quantiles
from src.analytics.queries import load_training_dataset_frame
from src.cli.console import (
    print_banner,
    print_msg,
    render_summary_table,
    status,
    step_progress,
    timed,
)
from src.config import (
    DB_PATH,
    FEATURE_COLS,
    MODEL_CONFIG,
    MODEL_PATH,
    TRAINING_CONFIG,
    ensure_data_dirs,
)


@dataclass(frozen=True)
class TemporalSplit:
    X_train: pd.DataFrame
    y_train: pd.Series
    X_val: pd.DataFrame
    y_val: pd.Series
    X_test: pd.DataFrame
    y_test: pd.Series
    test_start_date: pd.Timestamp


def print_header(db_path: Path, model_output_path: Path) -> None:
    print_banner(
        "Multi-Quantile Forecasting Engine",
        "Dual-Persona Topology • Multi-Output Quantiles (q10/q50/q90) • Config-Driven",
        [
            f"[dim cyan]Database: {db_path.name}[/dim cyan]",
            f"[dim yellow]Artifact: {model_output_path.name}[/dim yellow]  "
            "[bold green][Ready][/bold green]",
        ],
    )


def split_by_time(df: pd.DataFrame, embargo_days: int) -> TemporalSplit:
    train_cfg = TRAINING_CONFIG
    df = df.copy()
    df["price_date"] = pd.to_datetime(df["price_date"])
    df = df.sort_values("price_date").reset_index(drop=True)

    total_days = (df["price_date"].max() - df["price_date"].min()).days
    min_split_days = train_cfg["MIN_SPLIT_DAYS"]
    test_days = max(min_split_days, int(total_days * train_cfg["TEST_SPLIT_FRAC"]))
    val_days = max(min_split_days, int(total_days * train_cfg["VAL_SPLIT_FRAC"]))
    embargo_delta = pd.Timedelta(days=embargo_days)

    test_start_date = df["price_date"].max() - pd.Timedelta(days=test_days)
    val_end_date = test_start_date - embargo_delta
    val_start_date = val_end_date - pd.Timedelta(days=val_days)
    train_cutoff_date = val_start_date - embargo_delta

    X = fill_feature_defaults(df, FEATURE_COLS)
    y = df[train_cfg["TARGET_COL"]]

    train_mask = df["price_date"] <= train_cutoff_date
    val_mask = (df["price_date"] >= val_start_date) & (df["price_date"] <= val_end_date)
    test_mask = df["price_date"] >= test_start_date

    split = TemporalSplit(
        X_train=X.loc[train_mask],
        y_train=y.loc[train_mask],
        X_val=X.loc[val_mask],
        y_val=y.loc[val_mask],
        X_test=X.loc[test_mask],
        y_test=y.loc[test_mask],
        test_start_date=test_start_date,
    )
    if len(split.X_train) == 0 or len(split.X_val) == 0 or len(split.X_test) == 0:
        raise ValueError(
            f"Insufficient temporal span ({total_days}d) for 2x{embargo_days}d embargoes "
            f"(Train={len(split.X_train)}, Val={len(split.X_val)}, Test={len(split.X_test)}). "
            "Run training on the unpruned DuckDB before prune_db.py."
        )
    return split


def _fit_quantile_regressor(
    quantile: float,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
) -> xgb.XGBRegressor:
    model = xgb.XGBRegressor(
        objective="reg:quantileerror",
        quantile_alpha=quantile,
        **TRAINING_CONFIG["XGB_PARAMS"],
    )
    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    return model


def best_fbeta_threshold(
    y_true: pd.Series | np.ndarray,
    probs: np.ndarray,
    beta: float,
    *,
    clamp: tuple[float, float] = (
        TRAINING_CONFIG["TAU_CLAMP_MIN"],
        TRAINING_CONFIG["TAU_CLAMP_MAX"],
    ),
    fallback: float = TRAINING_CONFIG["DEFAULT_TAU_FALLBACK"],
) -> float:
    precisions, recalls, thresholds = precision_recall_curve(y_true, probs)
    if len(thresholds) == 0:
        return fallback
    beta_sq = beta**2
    f_scores = (1.0 + beta_sq) * (precisions * recalls) / ((beta_sq * precisions) + recalls + 1e-8)
    best_idx = int(np.argmax(f_scores))
    raw_tau = float(thresholds[min(best_idx, len(thresholds) - 1)])
    return max(clamp[0], min(clamp[1], raw_tau))


def calibrate_buyer_radar(
    q50_model: xgb.XGBRegressor,
    q90_model: xgb.XGBRegressor,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    *,
    spike_threshold_pct: float,
    f_beta: float,
) -> tuple[IsotonicRegression, float]:
    val_preds_q50 = q50_model.predict(X_val)
    val_preds_q90 = np.maximum(q90_model.predict(X_val), val_preds_q50)
    y_val_binary = (y_val >= spike_threshold_pct).astype(int)

    calibrator = IsotonicRegression(out_of_bounds="clip")
    calibrator.fit(val_preds_q90, y_val_binary)
    calibrated_probs_val = calibrator.transform(val_preds_q90)
    optimal_tau = best_fbeta_threshold(y_val_binary, calibrated_probs_val, beta=f_beta)
    return calibrator, optimal_tau


def train_dual_persona_engine(
    db_path: Path = DB_PATH, model_output_path: Path = MODEL_PATH
) -> None:
    print_header(db_path, model_output_path)

    if not db_path.exists():
        err_msg = f"Database not found at '{db_path}'. Run ETL first."
        print_msg(f"[bold red]✖ Error:[/bold red] {err_msg}", err=True)
        raise FileNotFoundError(err_msg)

    with timed() as elapsed:
        with status("[bold cyan]Loading training observations from DuckDB..."):
            df = load_training_dataset_frame(db_path)

        cfg = MODEL_CONFIG
        split = split_by_time(df, cfg["EMBARGO_DAYS"])

        print_msg(
            f"[bold white]Partition Breakdown:[/bold white] "
            f"Train: [cyan]{len(split.X_train):,}[/cyan] | "
            f"Val: [yellow]{len(split.X_val):,}[/yellow] | "
            f"Test: [green]{len(split.X_test):,}[/green] "
            f"({cfg['EMBARGO_DAYS']}D Embargo Protected)\n"
        )

        quantile_models: dict[float, xgb.XGBRegressor] = {}
        total_steps = len(cfg["QUANTILES"]) + 2
        with step_progress("[cyan]Training Quantile Models...", total=total_steps) as task:
            for quantile in cfg["QUANTILES"]:
                task.update(f"[bold cyan]Training Quantile Regressor q={quantile:.2f}...")
                quantile_models[quantile] = _fit_quantile_regressor(
                    quantile, split.X_train, split.y_train, split.X_val, split.y_val
                )
                task.advance()

            task.update(
                "[bold cyan]Calibrating Buyer Radar "
                f"(q_0.90 -> P(Spike >= {cfg['SPIKE_THRESHOLD_PCT']}%))..."
            )
            calibrator, optimal_tau_buyer = calibrate_buyer_radar(
                quantile_models[0.50],
                quantile_models[0.90],
                split.X_val,
                split.y_val,
                spike_threshold_pct=cfg["SPIKE_THRESHOLD_PCT"],
                f_beta=cfg["F_BETA_RECALL_WEIGHT"],
            )
            task.advance()

            task.update(
                f"[bold cyan]Threshold Optimized (F-beta={cfg['F_BETA_RECALL_WEIGHT']:.1f})..."
            )
            task.advance()

        holdout_bundle = ForecastBundle(
            quantile_models=quantile_models,
            isotonic_calibrator=calibrator,
            feature_cols=tuple(FEATURE_COLS),
            tau_buyer_radar=optimal_tau_buyer,
            mae_pct=0.0,
            split_date=str(split.test_start_date.date()),
        )
        preds = predict_quantiles(holdout_bundle, split.X_test)
        test_q50_mae = float(mean_absolute_error(split.y_test, preds.q50))

        flipper_signals = (preds.q10 >= cfg["Q10_FLOOR_PCT"]) & (
            preds.q50 >= cfg["FLIPPER_FEE_HURDLE_PCT"]
        )
        buyer_radar_signals = preds.move_prob >= optimal_tau_buyer

        y_test_spikes = (split.y_test >= cfg["SPIKE_THRESHOLD_PCT"]).astype(int)
        buyer_recall = (
            float(y_test_spikes[buyer_radar_signals].sum() / max(1, y_test_spikes.sum())) * 100.0
        )

        print_msg("")
        render_summary_table(
            "[bold white]DUAL-PERSONA MODEL EVALUATION DIAGNOSTICS[/bold white]",
            columns=[
                ("Diagnostic Dimension", {"style": "bold white"}),
                ("Holdout Test Metric", {"justify": "right", "style": "bold green"}),
                ("Operational Persona Impact", {"justify": "left", "style": "cyan"}),
            ],
            rows=[
                (
                    "Median Forecast MAE (q_0.50)",
                    f"{test_q50_mae:.2f}%",
                    "Symmetric, unskewed baseline for both personas",
                ),
                (
                    f"Buyer Radar Spike Recall (F{cfg['F_BETA_RECALL_WEIGHT']})",
                    f"{buyer_recall:.1f}%",
                    f"Catches breakouts early (Threshold: τ={optimal_tau_buyer:.3f})",
                ),
                (
                    f"Flipper Triggers (q_0.50 >= {cfg['FLIPPER_FEE_HURDLE_PCT']}%, "
                    f"q_0.10 >= {cfg['Q10_FLOOR_PCT']}%)",
                    f"{int(flipper_signals.sum()):,} trades",
                    "Median return clears fee hurdle with downside shield",
                ),
                (
                    "Buyer Radar Triggers",
                    f"{int(buyer_radar_signals.sum()):,} alerts",
                    "Actionable heads-up on right-tail momentum",
                ),
            ],
            border_style="bright_black",
            header_style="bold magenta",
        )
        print_msg("")

        ensure_data_dirs()
        model_output_path.parent.mkdir(parents=True, exist_ok=True)
        final_bundle = ForecastBundle(
            quantile_models=quantile_models,
            isotonic_calibrator=calibrator,
            feature_cols=tuple(FEATURE_COLS),
            tau_buyer_radar=optimal_tau_buyer,
            mae_pct=test_q50_mae,
            split_date=str(split.test_start_date.date()),
        )
        joblib.dump(final_bundle.to_artifact(), model_output_path)

        print_msg(
            f"[bold green]✔ Dual-Persona Engine Serialized:[/bold green] "
            f"{model_output_path} in {elapsed():.1f}s"
        )


if __name__ == "__main__":
    train_dual_persona_engine(DB_PATH, MODEL_PATH)
