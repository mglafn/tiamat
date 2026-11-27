"""
src/cli/reports.py
------------------
Rich report renderers for backtest, live market scan, buyer dip radar,
and CPCV verification scorecards.
"""

from typing import Any, Mapping, Optional, Sequence

import pandas as pd

from src.cli.console import Panel, Table, Text, box, console, print_banner
from src.cli.labels import (
    BACKTEST_BANNER_SUBTITLE,
    BACKTEST_BANNER_TITLE,
    DIRECTIONAL_ALPHA_SECTION,
    Q10_FLOOR_COLUMN,
    RISK_SHIELD_BANNER_TAG,
    SCAN_BANNER_SUBTITLE,
    SCAN_BANNER_TITLE,
    SIZING_UNITS_COLUMN,
)
from src.config import MODEL_CONFIG, TRAINING_CONFIG

ColumnSpec = tuple[str, Mapping[str, Any]]


def _make_table(
    title: Optional[str],
    columns: Sequence[ColumnSpec],
    *,
    header_style: str = "bold cyan",
    border_style: str = "bright_black",
) -> Table:
    table = Table(
        title=title,
        box=box.ROUNDED,
        border_style=border_style,
        header_style=header_style,
        expand=True,
    )
    for col_name, col_kwargs in columns:
        table.add_column(col_name, **col_kwargs)
    return table


def _card_columns(
    *, name_header: str = "Card SKU / Name", max_width: Optional[int] = None
) -> list[ColumnSpec]:
    name_kwargs: dict[str, Any] = {"style": "bold white"}
    if max_width is not None:
        name_kwargs["max_width"] = max_width
        name_kwargs["overflow"] = "ellipsis"
    return [
        (name_header, name_kwargs),
        ("Set", {"justify": "center", "style": "cyan"}),
        ("Finish", {"justify": "center", "style": "yellow"}),
    ]


def _card_cells(row: Mapping[str, Any] | pd.Series) -> tuple[str, str, str]:
    return (row["name"], row["set_code"], str(row["finish"]).upper())


def _render_funnel(
    title: str,
    stage_header: str,
    constraint_header: str,
    funnel: Mapping[str, int],
    total: int,
    descriptions: Mapping[str, str],
) -> None:
    funnel_table = _make_table(
        title,
        [
            (stage_header, {"style": "bold white"}),
            ("Passing Candidates", {"justify": "right", "style": "cyan"}),
            ("Funnel Retention", {"justify": "right", "style": "bold yellow"}),
            (constraint_header, {"style": "dim"}),
        ],
        header_style="bold blue",
    )
    for stage, count in funnel.items():
        pct = f"{(count / total) * 100:.3f}%" if total > 0 else "0%"
        desc = descriptions.get(stage, "Analytical risk filter")
        funnel_table.add_row(stage, f"{count:,}", pct, desc)
    console.print(funnel_table)
    console.print()


def _render_trade_blotter(
    trades: list[dict[str, Any]], title: str, header_style: str, metric_style: str
) -> None:
    table = _make_table(
        title,
        [
            ("Execution Date", {"style": "dim"}),
            *_card_columns(),
            ("Units", {"justify": "right", "style": "bold white"}),
            ("Cost Basis", {"justify": "right"}),
            ("Realized Exit", {"justify": "right"}),
            ("Net Profit", {"justify": "right", "style": metric_style}),
            ("Net ROI", {"justify": "right", "style": metric_style}),
        ],
        header_style=header_style,
    )
    for row in trades:
        table.add_row(
            row["price_date"],
            *_card_cells(row),
            str(row.get("allocated_units", 1)),
            f"${row['basis']:.2f}",
            f"${row['realized_exit_payout']:.2f}",
            f"${row['total_profit']:+,.2f}",
            f"{row['net_roi_pct']:+.1f}%",
        )
    console.print(table)
    console.print()


def render_terminal_scorecard(payload: Mapping[str, Any]) -> None:
    summary = payload["summary"]
    ablation = payload["ablation"]
    funnel = payload.get("funnel", {})
    top_trades = payload["top_trades"]
    worst_trades = payload.get("worst_trades", [])

    embargo_days = MODEL_CONFIG["EMBARGO_DAYS"]
    print_banner(
        BACKTEST_BANNER_TITLE,
        BACKTEST_BANNER_SUBTITLE,
        [
            f"[dim white]Window: {summary['test_start_date']} → "
            f"{summary['test_end_date']}[/dim white]",
            f"[dim white]Universe: {summary['test_universe_count']:,} "
            "active candidate instances[/dim white]  "
            rf"[bold green]\[Verified {embargo_days}D Embargo][/bold green]",
        ],
        brand="TIAMAT QUANT ARBITRAGE TERMINAL",
    )

    if funnel:
        _render_funnel(
            "[bold white]1. DEFENSIVE SIGNAL FUNNEL & MULTI-LAYERED GATE RETENTION[/bold white]",
            "Defensive Filter / Risk Gate",
            "Filtration Function",
            funnel,
            summary["test_universe_count"],
            {
                "Total Test Candidates": "Unfiltered out-of-time candidate universe",
                "Stage 1 Spike Mover (τ)": "Right-tail upward spike conviction (P >= tau)",
                "q10 Downside Floor Passed": (
                    f"10th percentile return floor (q10 >= {MODEL_CONFIG['Q10_FLOOR_PCT']:.1f}%)"
                ),
                "Set Decay Filter Passed": (
                    "Dynamic falling knife decay filter "
                    f"(>= {MODEL_CONFIG['DECAY_VELOCITY_FLOOR_PCT']:.1f}%/day)"
                ),
                "Net ROI Hurdle Cleared": "Expected payout exceeds landed basis + fees",
            },
        )

    pnl = summary["total_net_profit"]
    roi = summary["portfolio_roi"]
    win_rate = summary["win_rate"]
    pnl_color = "bold green" if pnl >= 0 else "bold red"
    roi_color = "bold green" if roi >= 0 else "bold red"

    score_table = _make_table(
        "[bold white]2. STRATEGY PERFORMANCE SCORECARD & CAPITAL EFFICIENCY[/bold white]",
        [
            ("Net Realized PnL ($)", {"justify": "center"}),
            ("Portfolio ROI (%)", {"justify": "center"}),
            ("Win Rate (W / L Count)", {"justify": "center"}),
            ("Capital Committed ($)", {"justify": "center"}),
            ("Ablation Loss Shield", {"justify": "center", "style": "dim green"}),
        ],
        header_style="bold cyan",
    )
    naive_loss_diff = ablation.get("naive_profit", 0.0) - pnl
    shield_msg = (
        f"+${abs(naive_loss_diff):,.2f} Preserved"
        if pnl >= ablation.get("naive_profit", 0.0)
        else "—"
    )
    score_table.add_row(
        f"[{pnl_color}]${pnl:+,.2f}[/{pnl_color}]",
        f"[{roi_color}]{roi:+.2f}%[/{roi_color}]",
        f"{win_rate:.1f}% ({summary['win_trades']}W / {summary['loss_trades']}L)",
        f"${summary['total_capital']:,.2f}",
        f"[bold green]{shield_msg}[/bold green]",
    )
    console.print(score_table)
    console.print()

    if len(top_trades) > 0:
        _render_trade_blotter(
            top_trades,
            f"[bold white]3. EXECUTED TRADES BLOTTER "
            f"(Showing Top {len(top_trades)} Alpha Executions)[/bold white]",
            header_style="bold green",
            metric_style="bold green",
        )
    else:
        console.print(
            "[dim yellow]ℹ No trades passed all defensive gates in this evaluation window. "
            "(Capital 100% preserved)[/dim yellow]\n"
        )

    if len(worst_trades) > 0:
        _render_trade_blotter(
            worst_trades,
            f"[bold white]4. DRAWDOWN & LOSS DIAGNOSTICS "
            f"(Showing Worst {len(worst_trades)} Positions)[/bold white]",
            header_style="bold red",
            metric_style="bold red",
        )


def render_market_scan_report(payload: Mapping[str, Any]) -> None:
    meta = payload["meta"]
    funnel = payload["funnel"]
    spatial_arbs = payload["spatial_arbitrage"]
    directional_alpha = payload["directional_alpha"]
    vetoed_traps = payload["vetoed_traps"]

    print_banner(
        SCAN_BANNER_TITLE,
        SCAN_BANNER_SUBTITLE,
        [
            f"[dim white]Market Date: {meta['latest_date']}[/dim white]",
            f"[dim white]Universe: {meta['scanned_universe']:,} Active SKUs[/dim white]  "
            f"{RISK_SHIELD_BANNER_TAG}",
        ],
        brand="TIAMAT QUANT ARBITRAGE TERMINAL",
    )

    roi_hurdle = meta.get("min_net_roi_pct", MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"])
    tau_val = meta.get("prob_threshold", TRAINING_CONFIG["DEFAULT_TAU_FALLBACK"])
    _render_funnel(
        "[bold white]1. LIVE DEFENSIVE SIGNAL FUNNEL[/bold white]",
        "Scanning / Vetting Stage",
        "Gate Constraint",
        funnel,
        meta["scanned_universe"],
        {
            "Total Scanned Active SKUs": "Unfiltered live active catalog records",
            "Stage 1 Spike Mover (τ)": (
                f"Upward right-tail breakout probability (P >= {tau_val:.2f})"
            ),
            "q10 Downside Floor Passed": (
                f"10th percentile return floor >= {MODEL_CONFIG['Q10_FLOOR_PCT']:.1f}%"
            ),
            "Set Decay Filter Passed": (
                "Price decay derivative >= "
                f"{MODEL_CONFIG['DECAY_VELOCITY_FLOOR_PCT']:.2f}%/day (Knife Filter)"
            ),
            "Net ROI Hurdle Cleared": f"Expected net ROI >= {roi_hurdle:.1f}%",
        },
    )

    if len(spatial_arbs) > 0:
        arb_table = _make_table(
            f"[bold white]2. INSTANTANEOUS SPATIAL ARBITRAGE "
            f"(Showing Top {len(spatial_arbs)} Locked Spreads)[/bold white]",
            [
                *_card_columns(max_width=26),
                ("TCG Retail", {"justify": "right"}),
                ("Landed Cost", {"justify": "right", "style": "dim"}),
                ("CK Credit", {"justify": "right", "style": "cyan"}),
                ("Net Spread", {"justify": "right", "style": "bold green"}),
                ("Spread %", {"justify": "right", "style": "bold green"}),
            ],
            header_style="bold green",
        )
        for a in spatial_arbs:
            arb_table.add_row(
                *_card_cells(a),
                f"${a['tcg_price']:.2f}",
                f"${a['total_acquisition_basis']:.2f}",
                f"${a['ck_store_credit_payout']:.2f}",
                f"+${a['price_spread']:.2f}",
                f"{a['spread_pct']:+.1f}%",
            )
        console.print(arb_table)
        console.print()
    else:
        console.print(
            "[dim yellow]ℹ No spatial arbitrage spreads cleared acquisition basis "
            "and fee hurdles today.[/dim yellow]\n"
        )

    if len(directional_alpha) > 0:
        alpha_table = _make_table(
            f"[bold white]3. {DIRECTIONAL_ALPHA_SECTION} "
            f"(Showing Top {len(directional_alpha)})[/bold white]",
            [
                *_card_columns(max_width=24),
                ("Close", {"justify": "right"}),
                ("Pred Gain", {"justify": "right", "style": "yellow"}),
                (Q10_FLOOR_COLUMN, {"justify": "right", "style": "green"}),
                ("E[Net ROI]", {"justify": "right", "style": "bold green"}),
                (SIZING_UNITS_COLUMN, {"justify": "right", "style": "bold white"}),
                ("Target Payout", {"justify": "right", "style": "dim green"}),
            ],
            header_style="bold cyan",
        )
        for d in directional_alpha:
            alpha_table.add_row(
                *_card_cells(d),
                f"${d['current_price']:.2f}",
                f"{d['pred_magnitude']:+.1f}%",
                f"{d['cqr_lpb']:+.1f}%",
                f"{d['exp_net_roi_pct']:+.1f}%",
                f"{d['allocated_units']} units",
                f"${d['exp_exit_payout']:.2f}",
            )
        console.print(alpha_table)
        console.print()
    else:
        console.print(
            "[dim green]🛡 Defensive Veto Active: No directional signals cleared downside floor "
            "& decay gates. (Capital 100% Preserved)[/dim green]\n"
        )

    if len(vetoed_traps) > 0:
        trap_table = _make_table(
            "[bold white]4. TOP VETOED VALUE TRAPS "
            "(Active Friction & Crash Defense Proof)[/bold white]",
            [
                *_card_columns(max_width=24),
                ("Price", {"justify": "right", "style": "dim"}),
                ("ML Pred %", {"justify": "right", "style": "yellow"}),
                (Q10_FLOOR_COLUMN, {"justify": "right", "style": "dim"}),
                ("Defensive Veto Reason", {"style": "bold magenta"}),
            ],
            header_style="bold magenta",
        )
        for t in vetoed_traps:
            trap_table.add_row(
                *_card_cells(t),
                f"${t['current_price']:.2f}",
                f"{t['pred_magnitude']:+.1f}%",
                f"{t['cqr_lpb']:+.1f}%",
                t["veto_reason"],
            )
        console.print(trap_table)
        console.print()


def render_buyer_report(
    total_df: pd.DataFrame,
    floor_df: pd.DataFrame,
    breakout_df: pd.DataFrame,
    knife_df: pd.DataFrame,
    min_discount: float,
    tau: Optional[float] = None,
    top_n: Optional[int] = None,
) -> None:
    del tau, top_n
    header = Table.grid(expand=True)
    header.add_column(justify="left", ratio=3)
    header.add_column(justify="right", ratio=2)

    title = Text()
    title.append("TIAMAT QUANT TERMINAL", style="bold cyan")
    title.append(" │ ", style="dim white")
    title.append("Staple Floor & Dip Accumulator", style="bold green")
    title.append(
        "\nDeckbuilder Acquisition Radar • No Resale Friction • Mean-Reversion Timing",
        style="dim italic",
    )

    meta = Text()
    meta.append(f"Evaluated Staples: {len(total_df):,} SKUs\n", style="dim white")
    meta.append("Acquisition Drag: ", style="dim white")
    meta.append("0% Seller Fee (Direct Buy Mode)", style="bold green")
    header.add_row(title, meta)
    console.print(Panel(header, box=box.ROUNDED, border_style="green", padding=(0, 1)))
    console.print()

    if len(floor_df) > 0:
        table_floor = _make_table(
            "[bold green]1. CONFIRMED LOCAL FLOORS "
            "(Bleed Stopped • Ready to Buy for Decks)[/bold green]",
            [
                *_card_columns(name_header="Card Name", max_width=24),
                ("EDH Rank", {"justify": "center", "style": "dim"}),
                ("Current Ask", {"justify": "right"}),
                ("Landed Cost", {"justify": "right", "style": "dim"}),
                ("30D Baseline", {"justify": "right", "style": "cyan"}),
                ("Dip Discount", {"justify": "right", "style": "bold green"}),
                ("Dollar Savings", {"justify": "right", "style": "bold green"}),
                ("3D Velocity", {"justify": "right", "style": "dim"}),
            ],
            header_style="bold green",
        )
        for _, r in floor_df.iterrows():
            table_floor.add_row(
                *_card_cells(r),
                f"#{int(r['edhrec_rank']):,}" if pd.notna(r["edhrec_rank"]) else "—",
                f"${r['current_price']:.2f}",
                f"${r['buyer_landed_cost']:.2f}",
                f"${r['sma_30']:.2f}",
                f"-{r['discount_sma30_pct']:.1f}%",
                f"+${r['dollar_savings']:.2f}",
                f"{r['price_decay_velocity_3d']:+.2f}%/d",
            )
        console.print(table_floor)
        console.print()
    else:
        console.print(
            f"[dim yellow]ℹ No active staples have stabilized at >= "
            f"{min_discount:.1f}% discount today.[/dim yellow]\n"
        )

    if len(breakout_df) > 0:
        table_breakout = _make_table(
            "[bold yellow]2. PRE-SPIKE BREAKOUT ALERTS "
            "(Buy Immediately • High Probability of Markup)[/bold yellow]",
            [
                *_card_columns(name_header="Card Name", max_width=24),
                ("Current Price", {"justify": "right"}),
                ("Breakout Prob (P)", {"justify": "right", "style": "bold yellow"}),
                ("Predicted Spike", {"justify": "right", "style": "bold green"}),
                ("Projected 7D Price", {"justify": "right", "style": "cyan"}),
                ("Action Directive", {"style": "bold white"}),
            ],
            header_style="bold yellow",
        )
        for _, r in breakout_df.iterrows():
            proj_price = r["current_price"] * (1.0 + r["pred_spike_pct"] / 100.0)
            table_breakout.add_row(
                *_card_cells(r),
                f"${r['current_price']:.2f}",
                f"{r['move_prob']:.1%}",
                f"+{r['pred_spike_pct']:.1f}%",
                f"${proj_price:.2f}",
                "[bold red]BUY BEFORE SPIKE[/bold red]",
            )
        console.print(table_breakout)
        console.print()
    else:
        console.print(
            "[dim green]✔ No imminent buyout spikes detected across "
            "tracked staple universe.[/dim green]\n"
        )

    if len(knife_df) > 0:
        table_knife = _make_table(
            "[bold magenta]3. FALLING KNIFE VETO "
            "(Patience Shield • Bleed Still Accelerating)[/bold magenta]",
            [
                *_card_columns(name_header="Card Name", max_width=24),
                ("Current Ask", {"justify": "right"}),
                ("Discount vs 30D", {"justify": "right", "style": "magenta"}),
                ("Decay Velocity", {"justify": "right", "style": "bold red"}),
                ("Advisory Recommendation", {"style": "italic dim"}),
            ],
            header_style="bold magenta",
        )
        for _, r in knife_df.iterrows():
            table_knife.add_row(
                *_card_cells(r),
                f"${r['current_price']:.2f}",
                f"-{r['discount_sma30_pct']:.1f}%",
                f"{r['price_decay_velocity_3d']:.2f}%/d",
                "DO NOT BUY YET — Bleed active",
            )
        console.print(table_knife)
        console.print()


def render_cpcv_scorecard(
    total_instances: int,
    total_floor_entries: int,
    floor_acc: float,
    floor_avg: float,
    total_knife_vetoes: int,
    knife_acc: float,
    knife_avg: float,
    total_radar_alerts: int,
    radar_acc: float,
    radar_avg: float,
    buyer_alpha: float,
    dar: float,
    fir: float,
    cfg: Mapping[str, Any],
) -> None:
    del total_instances
    table = _make_table(
        "[bold white]COMBINATORIAL PURGED CROSS-VALIDATION (CPCV) SCORECARD[/bold white]",
        [
            ("Buyer Decision Signal", {"style": "bold white"}),
            ("Trigger Count", {"justify": "right", "style": "cyan"}),
            ("Ground Truth Target", {"style": "dim"}),
            ("Empirical Acc (%)", {"justify": "right", "style": "bold green"}),
            ("Avg 7D Realized Move", {"justify": "right", "style": "bold yellow"}),
        ],
        header_style="bold cyan",
    )
    table.add_row(
        "Confirmed Floor Entry",
        f"{total_floor_entries:,}",
        f"Card price held or bounced (Ret >= {cfg['SUPPORT_CUSHION_PCT']:.1f}%)",
        f"{floor_acc:.1f}%",
        f"{floor_avg:+.2f}%",
    )
    table.add_row(
        "Falling Knife Veto (Wait)",
        f"{total_knife_vetoes:,}",
        "Card continued bleeding (Ret < 0.0%)",
        f"{knife_acc:.1f}%",
        f"{knife_avg:+.2f}%",
    )
    if total_radar_alerts > 0:
        table.add_row(
            "Buyer Radar Breakout Alert",
            f"{total_radar_alerts:,}",
            f"Card realized upward spike (Ret >= +{MODEL_CONFIG['SPIKE_THRESHOLD_PCT']:.1f}%)",
            f"{radar_acc:.1f}%",
            f"{radar_avg:+.2f}%",
        )

    score_panel = Table(box=box.ROUNDED, border_style="green", expand=True)
    score_panel.add_column("Buyer Alpha (Savings vs 30D SMA)", justify="center", style="bold green")
    score_panel.add_column(
        f"Floor Integrity Rate (FIR >= {cfg['SUPPORT_CUSHION_PCT']}%)",
        justify="center",
        style="bold cyan",
    )
    score_panel.add_column(
        f"Drawdown Avoidance Rate (DAR > {cfg['DRAWDOWN_TOLERANCE_PCT']}%)",
        justify="center",
        style="bold white",
    )
    score_panel.add_row(f"+{buyer_alpha:.2f}%", f"{fir:.1f}%", f"{dar:.1f}%")

    console.print("\n")
    console.print(table)
    console.print()
    console.print(
        Panel(
            score_panel,
            title="[bold green]WHITE-PAPER SPECIFICATION PERFORMANCE METRICS[/bold green]",
            box=box.ROUNDED,
            border_style="green",
        )
    )
    console.print()
