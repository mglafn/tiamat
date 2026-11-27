"""
src/api/schemas.py
------------------
Pydantic response schemas for the Tiamat FastAPI microservice.
"""

from typing import Annotated, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from src.etl.schema import NO_SET_CODE, UNKNOWN_CARD_NAME


class HealthCheck(BaseModel):
    status: str
    db_connected: bool
    model_loaded: bool


class CatalogCard(BaseModel):
    uuid: str
    name: str
    set_code: str
    collector_number: Optional[str] = None


class CardVariant(BaseModel):
    uuid: str
    set_code: str
    collector_number: Optional[str] = None
    floor_price: Optional[float] = None
    edhrec_rank: Optional[int] = None


class PriceHistoryPoint(BaseModel):
    price_date: str
    price: float
    sma_7: Optional[float] = None
    sma_30: Optional[float] = None
    daily_return_pct: Optional[float] = None


class ArbitrageOpportunity(BaseModel):
    uuid: str
    name: str = UNKNOWN_CARD_NAME
    set_code: str = NO_SET_CODE
    collector_number: Optional[str] = None
    price_date: str
    finish: str
    tcg_price: float
    ck_price: float
    price_spread: float
    spread_pct: float


class PredictionResponse(BaseModel):
    uuid: str
    vendor: str
    finish: str
    current_price: float
    predicted_7d_price: float
    predicted_gain_pct: float
    model_mae: float
    move_prob: float
    cqr_lpb: float
    price_decay_velocity_3d: float
    amihud_illiquidity_30d: float
    directional_accuracy_pct: Optional[float] = None
    expected_net_payout: float
    net_expected_roi_pct: float
    is_dead_zone_clamped: bool
    kappa_risk: float
    allocated_kelly_units: int = 1
    is_defensive_vetoed: bool = False
    veto_reasons: List[str] = []


class CardMarketSummary(BaseModel):
    uuid: str
    name: str = UNKNOWN_CARD_NAME
    set_code: str = NO_SET_CODE
    collector_number: Optional[str] = None
    edhrec_rank: Optional[int] = None
    latest_price_date: Optional[str] = None
    total_market_variants: int = 1
    floor_price: Optional[float] = None
    avg_price: Optional[float] = None
    ceiling_price: Optional[float] = None
    primary_vendor: Optional[str] = None
    primary_finish: Optional[str] = None
    predicted_7d_price: Optional[float] = None
    predicted_gain_pct: Optional[float] = None


class CardSearchResult(BaseModel):
    uuid: str
    name: str
    set_code: str
    collector_number: Optional[str] = None
    finish: str
    floor_price: float
    avg_price: float
    vendor_count: int


class BacktestParamsSchema(BaseModel):
    min_net_roi_pct: float
    tau: float
    filter_mode: str
    sizing: str
    top_daily: int
    is_pro: bool


class BacktestSummarySchema(BaseModel):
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


class BacktestAblationSchema(BaseModel):
    naive_trades: int
    naive_profit: float


class BacktestTradeRecord(BaseModel):
    uuid: str
    name: str
    set_code: str
    finish: str
    price_date: str
    current_price: float
    basis: float
    realized_exit_payout: float
    actual_future_price: float
    allocated_units: int
    total_profit: float
    net_roi_pct: float
    is_win: bool


class BacktestEmptyResponse(BaseModel):
    status: Literal["empty"]
    message: str


class BacktestSuccessResponse(BaseModel):
    status: Literal["success"]
    params: BacktestParamsSchema
    funnel: dict[str, int]
    summary: BacktestSummarySchema
    ablation: BacktestAblationSchema
    top_trades: List[BacktestTradeRecord]
    worst_trades: List[BacktestTradeRecord]


BacktestResponse = Annotated[
    Union[BacktestSuccessResponse, BacktestEmptyResponse], Field(discriminator="status")
]
