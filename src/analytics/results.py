"""
src/analytics/results.py
------------------------
Typed parameter and payload shapes shared across analytics compute functions and CLI reports.
"""

from dataclasses import dataclass
from typing import Any, Literal, Optional, TypedDict

import pandas as pd

from src.analytics.sizing import SizingMode
from src.config import MODEL_CONFIG

FilterMode = Literal["cqr_veto", "exp_roi", "win_roi"]


def money(value: Any) -> Optional[float]:
    """Round numeric values to 2 decimal places for display/API serialization."""
    if value is None or pd.isna(value):
        return None
    return round(float(value), 2)


@dataclass(frozen=True)
class BacktestParams:
    min_net_roi_pct: float = MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"]
    tau: Optional[float] = None
    filter_mode: FilterMode = "cqr_veto"
    sizing: SizingMode = "kelly"
    top_daily: int = 0
    show_ablation: bool = True
    is_pro: bool = False
    top_n_records: int = 8


class BacktestSummary(TypedDict):
    total_trades: int
    win_trades: int
    loss_trades: int
    win_rate: float
    total_capital: float
    total_net_profit: float
    portfolio_roi: float
    test_universe_count: int
    test_start_date: str
    test_end_date: str


class BacktestEmptyResult(TypedDict):
    status: Literal["empty"]
    message: str


class BacktestSuccessResult(TypedDict):
    status: Literal["success"]
    params: dict[str, Any]
    funnel: dict[str, int]
    summary: BacktestSummary
    ablation: dict[str, Any]
    top_trades: list[dict[str, Any]]
    worst_trades: list[dict[str, Any]]


BacktestResult = BacktestSuccessResult | BacktestEmptyResult


class MarketScanEmptyResult(TypedDict):
    status: Literal["empty"]
    message: str


class MarketScanSuccessResult(TypedDict):
    status: Literal["success"]
    meta: dict[str, Any]
    funnel: dict[str, int]
    spatial_arbitrage: list[dict[str, Any]]
    directional_alpha: list[dict[str, Any]]
    vetoed_traps: list[dict[str, Any]]


MarketScanResult = MarketScanSuccessResult | MarketScanEmptyResult
