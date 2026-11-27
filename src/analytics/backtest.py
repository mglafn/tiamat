"""
src/analytics/backtest.py
-------------------------
Out-of-time chronological holdout simulation for Direct flips and loss-shield ablation.
"""

import argparse
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from src.analytics.condition import DEFAULT_CONDITION_POLICY
from src.analytics.inference import (
    BuyerRadarProxyFlipperRule,
    evaluate_direct_flip_frame,
    load_forecast_bundle,
    score_candidates,
)
from src.analytics.queries import load_backtest_frame
from src.analytics.results import BacktestParams, BacktestResult, FilterMode, money
from src.analytics.sizing import SizingMode, sizing_policy_for
from src.cli.console import print_msg
from src.cli.reports import render_terminal_scorecard
from src.config import DB_PATH, FEE_CONFIG, MODEL_PATH, TRAINING_CONFIG
from src.pricing.fees import calculate_direct_payout_series


def evaluate_dataframe_trades(
    df: pd.DataFrame, is_pro: bool, sizing: Optional[SizingMode] = None
) -> pd.DataFrame:
    required_cols = [
        "allocated_units",
        "actual_future_price",
        "realized_exit_payout",
        "unit_profit",
        "net_roi_pct",
        "is_win",
        "total_cost",
        "total_profit",
    ]
    if len(df) == 0:
        out = df.copy()
        for col in required_cols:
            out[col] = pd.Series(dtype="float64" if col != "is_win" else "bool")
        return out

    out = df.copy()
    if sizing is not None or "allocated_units" not in out.columns:
        allocator = sizing_policy_for(sizing or "flat")
        amihud_col = out["amihud_illiquidity_30d"] if "amihud_illiquidity_30d" in out else None
        out["allocated_units"] = allocator.allocate(
            expected_roi_pct=out["exp_net_roi_pct"],
            lower_bound_return_pct=out["cqr_lpb"],
            basis=out["basis"],
            amihud=amihud_col,
        )

    out["actual_future_price"] = out["current_price"] * (1.0 + out["target_return_7d_pct"] / 100.0)
    raw_realized_payout = calculate_direct_payout_series(
        out["actual_future_price"], clamp_dead_zone=True, is_pro=is_pro
    )
    realized_kappa = DEFAULT_CONDITION_POLICY.evaluate(out["actual_future_price"])

    out["realized_exit_payout"] = raw_realized_payout * realized_kappa
    out["unit_profit"] = out["realized_exit_payout"] - out["basis"]
    out["net_roi_pct"] = (out["unit_profit"] / out["basis"]) * 100.0
    out["is_win"] = out["unit_profit"] > 0
    out["total_cost"] = out["basis"] * out["allocated_units"]
    out["total_profit"] = out["unit_profit"] * out["allocated_units"]
    return out


def _trade_records(df_slice: pd.DataFrame) -> list[dict[str, Any]]:
    if len(df_slice) == 0 or "total_profit" not in df_slice.columns:
        return []
    return [
        {
            "uuid": r["uuid"],
            "name": r["name"],
            "set_code": r["set_code"],
            "finish": r["finish"],
            "price_date": str(r["price_date"].date()),
            "current_price": money(r["current_price"]),
            "basis": money(r["basis"]),
            "realized_exit_payout": money(r["realized_exit_payout"]),
            "actual_future_price": money(r["actual_future_price"]),
            "allocated_units": int(r.get("allocated_units", 1)),
            "total_profit": money(r["total_profit"]),
            "net_roi_pct": money(r["net_roi_pct"]),
            "is_win": bool(r["is_win"]),
        }
        for _, r in df_slice.iterrows()
    ]


def compute_backtest(
    params: BacktestParams,
    *,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
) -> BacktestResult:
    """Execute out-of-time backtest simulation and return structured results."""
    if not model_path.exists() or not db_path.exists():
        raise FileNotFoundError(f"Missing database ({db_path}) or model artifact ({model_path}).")

    bundle = load_forecast_bundle(model_path)
    prob_threshold = params.tau if params.tau is not None else bundle.tau_buyer_radar
    df = load_backtest_frame(db_path, min_price=FEE_CONFIG["DIRECT_FLOOR_USD"])

    if len(df) == 0:
        return {"status": "empty", "message": "No historical instances in dataset"}

    df["price_date"] = pd.to_datetime(df["price_date"])
    holdout_days = TRAINING_CONFIG["DEFAULT_HOLDOUT_DAYS"]
    test_start_date = (
        pd.to_datetime(bundle.split_date)
        if bundle.split_date
        else df["price_date"].max() - pd.Timedelta(days=holdout_days)
    )
    test_df = df[df["price_date"] >= test_start_date].copy().reset_index(drop=True)

    if len(test_df) == 0:
        return {"status": "empty", "message": f"No records >= {test_start_date.date()}"}

    test_df = score_candidates(bundle, test_df)
    sizing_policy = sizing_policy_for(params.sizing)
    test_df = evaluate_direct_flip_frame(test_df, is_pro=params.is_pro, sizing_policy=sizing_policy)

    rule = BuyerRadarProxyFlipperRule(
        prob_threshold=prob_threshold,
        min_net_roi_pct=params.min_net_roi_pct,
    )
    gates = rule.evaluate_batch(test_df)
    naive_mask = gates.stage1_spike & gates.roi_hurdle_ok
    if params.filter_mode in ("exp_roi", "win_roi"):
        active_mask = naive_mask
    else:
        active_mask = gates.stage1_spike & gates.q10_floor_ok & gates.decay_ok & gates.roi_hurdle_ok

    funnel_counts = gates.funnel_counts("Total Test Candidates", include_sizing=False)

    buy_signals = test_df[active_mask].copy()
    naive_signals = test_df[naive_mask].copy()

    if len(buy_signals) > 0:
        buy_signals = buy_signals.sort_values(by="exp_net_roi_pct", ascending=False)
        if params.top_daily > 0:
            buy_signals = (
                buy_signals.groupby("price_date", group_keys=False)
                .head(params.top_daily)
                .reset_index(drop=True)
            )

    buy_signals = evaluate_dataframe_trades(buy_signals, params.is_pro)
    if sizing_policy.requires_positive_units and len(buy_signals) > 0:
        buy_signals = buy_signals[buy_signals["allocated_units"] > 0].reset_index(drop=True)
    naive_signals = (
        evaluate_dataframe_trades(naive_signals, params.is_pro, sizing="flat")
        if params.show_ablation
        else naive_signals.iloc[0:0]
    )

    total_trades = len(buy_signals)
    win_trades = int(buy_signals["is_win"].sum()) if total_trades > 0 else 0
    loss_trades = total_trades - win_trades
    win_rate = (win_trades / total_trades) * 100.0 if total_trades > 0 else 0.0
    total_capital = float(buy_signals["total_cost"].sum()) if total_trades > 0 else 0.0
    total_net_profit = float(buy_signals["total_profit"].sum()) if total_trades > 0 else 0.0
    portfolio_roi = (total_net_profit / total_capital) * 100.0 if total_capital > 0 else 0.0

    top_trades = (
        _trade_records(
            buy_signals.sort_values(by="total_profit", ascending=False).head(params.top_n_records)
        )
        if total_trades > 0
        else []
    )
    worst_trades = (
        _trade_records(
            buy_signals[buy_signals["total_profit"] < 0]
            .sort_values(by="total_profit", ascending=True)
            .head(params.top_n_records)
        )
        if total_trades > 0
        else []
    )

    return {
        "status": "success",
        "params": {
            "min_net_roi_pct": params.min_net_roi_pct,
            "tau": prob_threshold,
            "filter_mode": params.filter_mode,
            "sizing": params.sizing,
            "top_daily": params.top_daily,
            "is_pro": params.is_pro,
        },
        "funnel": funnel_counts,
        "summary": {
            "total_trades": total_trades,
            "win_trades": win_trades,
            "loss_trades": loss_trades,
            "win_rate": round(win_rate, 2),
            "total_capital": round(total_capital, 2),
            "total_net_profit": round(total_net_profit, 2),
            "portfolio_roi": round(portfolio_roi, 2),
            "test_universe_count": len(test_df),
            "test_start_date": str(test_start_date.date()),
            "test_end_date": str(test_df["price_date"].max().date()),
        },
        "ablation": {
            "naive_trades": len(naive_signals),
            "naive_profit": (
                round(float(naive_signals["total_profit"].sum()), 2)
                if len(naive_signals) > 0
                else 0.0
            ),
        },
        "top_trades": top_trades,
        "worst_trades": worst_trades,
    }


def run_arbitrage_backtest(
    min_net_roi_pct: float = 8.0,
    tau: Optional[float] = None,
    filter_mode: FilterMode = "cqr_veto",
    sizing: SizingMode = "kelly",
    top_daily: int = 0,
    show_ablation: bool = True,
    is_pro: bool = False,
    db_path: Path = DB_PATH,
    model_path: Path = MODEL_PATH,
    as_dict: bool = False,
    top_n_records: int = 8,
):
    params = BacktestParams(
        min_net_roi_pct=min_net_roi_pct,
        tau=tau,
        filter_mode=filter_mode,
        sizing=sizing,
        top_daily=top_daily,
        show_ablation=show_ablation,
        is_pro=is_pro,
        top_n_records=top_n_records,
    )
    try:
        payload = compute_backtest(params, db_path=db_path, model_path=model_path)
    except FileNotFoundError as exc:
        if as_dict:
            raise
        print_msg(f"[bold red]Error:[/bold red] {exc}", err=True)
        return None

    if not as_dict and payload["status"] == "success":
        render_terminal_scorecard(payload)

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Tiamat Quant Terminal Backtest Engine")
    parser.add_argument("--hurdle", type=float, default=8.0, help="Minimum net ROI %% hurdle")
    parser.add_argument(
        "--tau",
        type=float,
        default=None,
        help="Spike probability threshold (default: auto from model)",
    )
    parser.add_argument(
        "--sizing", choices=["flat", "kelly"], default="kelly", help="Position sizing model"
    )
    parser.add_argument("--top-daily", type=int, default=0, help="Daily trade cap")
    args = parser.parse_args()

    run_arbitrage_backtest(
        min_net_roi_pct=args.hurdle, tau=args.tau, sizing=args.sizing, top_daily=args.top_daily
    )


if __name__ == "__main__":
    main()
