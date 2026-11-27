"""
src/analytics/scan_buyer_dips.py
---------------------------------
Generalist Buyer & Deckbuilder Dip Scanner.
Analyzes acquisition value, moving-average discounts, floor stabilization,
and pre-spike breakout warnings for players with zero intention of reselling.
"""

import argparse
from pathlib import Path
from typing import NamedTuple, Optional

import pandas as pd

from src.analytics.inference import (
    fill_feature_defaults,
    predict_buyer_breakout,
    try_load_forecast_bundle,
)
from src.analytics.queries import load_latest_market_features
from src.cli.console import print_msg
from src.cli.reports import render_buyer_report
from src.config import DB_PATH, FEE_CONFIG, MODEL_CONFIG, MODEL_PATH, TRAINING_CONFIG
from src.pricing.fees import landed_basis_series


class BuyerDipResults(NamedTuple):
    total_df: pd.DataFrame
    floor_df: pd.DataFrame
    breakout_df: pd.DataFrame
    knife_df: pd.DataFrame
    prob_threshold: float


def compute_buyer_dips(
    *,
    min_discount_pct: float = 8.0,
    max_edhrec_rank: int = 1500,
    min_price: float = 1.50,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    top_n: int = 8,
    reserved_only: bool = False,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
) -> Optional[BuyerDipResults]:
    """Compute buyer dip floors, pre-spike breakout alerts, and falling-knife vetoes."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found at {db_path}. Please run ETL first.")

    df = load_latest_market_features(
        db_path,
        min_price=min_price,
        extra_feature_cols=("sma_7", "sma_30", "microstructure_regime"),
        extra_dim_cols=("collector_number", "edhrec_rank", "rarity"),
        max_edhrec_rank=max_edhrec_rank,
        reserved_only=reserved_only,
    )
    if len(df) == 0:
        return None

    df["discount_sma30_pct"] = ((df["sma_30"] - df["current_price"]) / df["sma_30"]) * 100.0
    df["dollar_savings"] = df["sma_30"] - df["current_price"]
    df["buyer_landed_cost"] = landed_basis_series(
        df["current_price"], tax_rate=tax_rate, channel="buyer"
    )

    df["move_prob"] = 0.0
    df["pred_spike_pct"] = 0.0
    prob_threshold = TRAINING_CONFIG["DEFAULT_TAU_FALLBACK"]

    bundle = try_load_forecast_bundle(model_path)
    if bundle is not None:
        prob_threshold = bundle.tau_buyer_radar
        if all(c in df.columns for c in bundle.feature_cols):
            X = fill_feature_defaults(df, bundle.feature_cols)
            move_prob, pred_q90 = predict_buyer_breakout(bundle, X)
            df["move_prob"] = move_prob
            df["pred_spike_pct"] = pred_q90

    floor_mask = (df["microstructure_regime"] == "CONFIRMED_LOCAL_BOTTOM") & (
        df["discount_sma30_pct"] >= min_discount_pct
    )
    breakout_mask = (df["move_prob"] >= prob_threshold) & (
        df["pred_spike_pct"] >= MODEL_CONFIG["SPIKE_THRESHOLD_PCT"]
    )
    knife_mask = (df["microstructure_regime"] == "FALLING_KNIFE") & (~breakout_mask)

    floor_df = df[floor_mask].sort_values(by="discount_sma30_pct", ascending=False).head(top_n)
    breakout_df = df[breakout_mask].sort_values(by="move_prob", ascending=False).head(top_n)
    knife_df = df[knife_mask].sort_values(by="price_decay_velocity_3d", ascending=True).head(top_n)

    return BuyerDipResults(
        total_df=df,
        floor_df=floor_df,
        breakout_df=breakout_df,
        knife_df=knife_df,
        prob_threshold=prob_threshold,
    )


def scan_buyer_dips(
    min_discount_pct: float = 8.0,
    max_edhrec_rank: int = 1500,
    min_price: float = 1.50,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    top_n: int = 8,
    reserved_only: bool = False,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
) -> Optional[BuyerDipResults]:
    try:
        results = compute_buyer_dips(
            min_discount_pct=min_discount_pct,
            max_edhrec_rank=max_edhrec_rank,
            min_price=min_price,
            tax_rate=tax_rate,
            top_n=top_n,
            reserved_only=reserved_only,
            db_path=db_path,
            model_path=model_path,
        )
    except FileNotFoundError as exc:
        print_msg(f"[bold red]Error:[/bold red] {exc}", err=True)
        return None

    if results is None:
        print_msg("[yellow]No cards matched the requested staple criteria.[/yellow]", err=True)
        return None

    render_buyer_report(
        results.total_df,
        results.floor_df,
        results.breakout_df,
        results.knife_df,
        min_discount_pct,
        results.prob_threshold,
        top_n,
    )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tiamat Quant Terminal - Generalist Buyer & Deckbuilder Dip Scanner",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--min-discount", type=float, default=8.0, help="Minimum %% discount below 30D SMA"
    )
    parser.add_argument(
        "--max-rank", type=int, default=1500, help="Max EDHREC rank filter (0 for all cards)"
    )
    parser.add_argument(
        "--min-price", type=float, default=2.00, help="Minimum retail floor price to evaluate"
    )
    parser.add_argument(
        "--tax-pct",
        "--tax",
        dest="tax",
        type=float,
        default=7.5,
        help="Estimated local sales tax %%",
    )
    parser.add_argument(
        "--top", "-n", type=int, default=8, help="Number of records to display in each section"
    )
    parser.add_argument(
        "--reserved-only", action="store_true", help="Scan only Reserved List assets"
    )
    args = parser.parse_args()

    scan_buyer_dips(
        min_discount_pct=args.min_discount,
        max_edhrec_rank=args.max_rank,
        min_price=args.min_price,
        tax_rate=args.tax / 100.0,
        top_n=args.top,
        reserved_only=args.reserved_only,
    )


if __name__ == "__main__":
    main()
