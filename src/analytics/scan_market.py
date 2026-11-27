"""
src/analytics/scan_market.py
----------------------------
Live cross-venue spatial arbitrage and defensive Direct directional alpha scanner.
"""

import argparse
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from src.analytics.inference import (
    BuyerRadarProxyFlipperRule,
    evaluate_direct_flip_frame,
    load_forecast_bundle,
    score_candidates,
)
from src.analytics.queries import load_latest_market_features, load_spatial_arbitrage
from src.analytics.results import MarketScanResult, money
from src.analytics.sizing import SizingMode, sizing_policy_for
from src.cli.console import print_msg
from src.cli.reports import render_market_scan_report
from src.config import DB_PATH, FEE_CONFIG, MODEL_CONFIG, MODEL_PATH


def _sanitize_scan_rows(df_sub: pd.DataFrame) -> list[dict[str, Any]]:
    if len(df_sub) == 0:
        return []
    return [
        {
            "uuid": r["uuid"],
            "name": r["name"],
            "set_code": r["set_code"],
            "finish": r["finish"],
            "current_price": money(r["current_price"]),
            "pred_magnitude": money(r.get("pred_magnitude", 0.0)),
            "cqr_lpb": money(r.get("cqr_lpb", 0.0)),
            "exp_net_roi_pct": money(r.get("exp_net_roi_pct", 0.0)),
            "exp_exit_payout": money(r.get("exp_exit_payout", 0.0)),
            "allocated_units": int(r.get("allocated_units", 1)),
            "veto_reason": r.get("veto_reason", None),
        }
        for _, r in df_sub.iterrows()
    ]


def compute_market_scan(
    *,
    min_net_roi_pct: float = MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"],
    min_spread: float = 0.0,
    tau: Optional[float] = None,
    sizing: SizingMode = "kelly",
    is_pro: bool = False,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
    top_n_records: int = 8,
) -> MarketScanResult:
    """Score live feature snapshots and return spatial/directional market scan results."""
    if not model_path.exists() or not db_path.exists():
        raise FileNotFoundError(f"Missing database ({db_path}) or model artifact ({model_path}).")

    bundle = load_forecast_bundle(model_path)
    prob_threshold = tau if tau is not None else bundle.tau_buyer_radar

    spatial_df = load_spatial_arbitrage(db_path, min_spread=min_spread, limit=top_n_records)
    market_df = load_latest_market_features(
        db_path, min_price=FEE_CONFIG["DIRECT_FLOOR_USD"], order_by_price_desc=True
    )

    if len(market_df) == 0:
        return {"status": "empty", "message": "No active market records found"}

    market_df = score_candidates(bundle, market_df)
    sizing_policy = sizing_policy_for(sizing)
    market_df = evaluate_direct_flip_frame(market_df, is_pro=is_pro, sizing_policy=sizing_policy)

    rule = BuyerRadarProxyFlipperRule(
        prob_threshold=prob_threshold,
        min_net_roi_pct=min_net_roi_pct,
    )
    gates = rule.evaluate_batch(market_df)
    funnel_counts = gates.funnel_counts("Total Scanned Active SKUs", include_sizing=True)

    directional_candidates = (
        market_df[gates.passed]
        .copy()
        .sort_values(by="exp_net_roi_pct", ascending=False)
        .head(top_n_records)
    )
    trap_mask = gates.stage1_spike & (~gates.passed)
    vetoed_df = (
        market_df[trap_mask]
        .copy()
        .sort_values(by="pred_magnitude", ascending=False)
        .head(top_n_records)
    )
    if len(vetoed_df) > 0:
        vetoed_df["veto_reason"] = vetoed_df.apply(rule.primary_veto_reason, axis=1)

    return {
        "status": "success",
        "meta": {
            "latest_date": str(market_df["price_date"].max().date()),
            "scanned_universe": len(market_df),
            "prob_threshold": prob_threshold,
            "min_net_roi_pct": min_net_roi_pct,
        },
        "funnel": funnel_counts,
        "spatial_arbitrage": spatial_df.to_dict(orient="records"),
        "directional_alpha": _sanitize_scan_rows(directional_candidates),
        "vetoed_traps": _sanitize_scan_rows(vetoed_df),
    }


def scan_live_market(
    min_net_roi_pct: float = 8.0,
    min_spread: float = 0.0,
    tau: Optional[float] = None,
    sizing: SizingMode = "kelly",
    is_pro: bool = False,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
    top_n_records: int = 8,
    as_dict: bool = False,
):
    try:
        payload = compute_market_scan(
            min_net_roi_pct=min_net_roi_pct,
            min_spread=min_spread,
            tau=tau,
            sizing=sizing,
            is_pro=is_pro,
            db_path=db_path,
            model_path=model_path,
            top_n_records=top_n_records,
        )
    except FileNotFoundError as exc:
        if as_dict:
            raise
        print_msg(f"[bold red]Error:[/bold red] {exc}", err=True)
        return None

    if not as_dict and payload["status"] == "success":
        render_market_scan_report(payload)

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tiamat Quant Terminal - Live Market Scanner (Spatial & CQR Directional)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--hurdle", type=float, default=8.0, help="Minimum expected net ROI %% hurdle"
    )
    parser.add_argument(
        "--min-spread",
        type=float,
        default=0.0,
        help="Minimum dollar price spread for spatial buylist arb",
    )
    parser.add_argument(
        "--tau",
        type=float,
        default=None,
        help="Spike probability threshold (default: auto from model)",
    )
    parser.add_argument(
        "--sizing", choices=["flat", "kelly"], default="kelly", help="Position sizing model"
    )
    parser.add_argument(
        "--pro", action="store_true", help="Use TCGplayer Pro seller rate card (+2.5%% Pro fee)"
    )
    parser.add_argument(
        "--top", "-n", type=int, default=8, help="Number of records to display in each section"
    )
    args = parser.parse_args()

    scan_live_market(
        min_net_roi_pct=args.hurdle,
        min_spread=args.min_spread,
        tau=args.tau,
        sizing=args.sizing,
        is_pro=args.pro,
        top_n_records=args.top,
    )


if __name__ == "__main__":
    main()
