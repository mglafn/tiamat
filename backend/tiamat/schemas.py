"""
tiamat/schemas.py
------------------
Pydantic response schemas for the Tiamat FastAPI service.
"""

from pydantic import BaseModel


class HealthCheck(BaseModel):
    status: str
    db_connected: bool
    model_loaded: bool
    snapshot_date: str | None = None
    snapshot_stale: bool = False


class PriceHistoryPoint(BaseModel):
    price_date: str
    price: float
    sma_7: float | None = None


class SignalItem(BaseModel):
    uuid: str
    name: str
    set_code: str
    finish: str
    price_date: str
    current_price: float
    spike_prob: float


class PredictionResponse(BaseModel):
    uuid: str
    finish: str
    rarity: str
    asof_date: str
    is_stale: bool = False
    current_price: float
    spike_prob: float
    spike_prob_threshold: float
    features: dict[str, int | float | None]


class LiftBucket(BaseModel):
    bucket: int
    label: str
    count: int
    prob_min: float
    prob_max: float
    mean_return_pct: float
    median_return_pct: float
    spike_rate_pct: float


class RankingMetrics(BaseModel):
    pr_auc: float
    top_20_pct: float
    top_5_pct: float
    top_2_pct: float
    top_1_pct: float
    top_100_per_day_pct: float


class CalibrationBin(BaseModel):
    label: str
    min_prob: float
    max_prob: float
    count: int
    pred_pct: float
    actual_pct: float


class FeePresetSummary(BaseModel):
    preset: str
    fee_pct: float
    flat_usd: float
    mean_return_pct: float
    win_rate_pct: float


class PriceTierSummary(BaseModel):
    tier: str
    count: int
    fee_presets: list[FeePresetSummary]


class ModelInfoResponse(BaseModel):
    schema_version: int
    trained_at: str = ""
    spike_return_pct: float
    spike_prob_threshold: float
    f_beta_weight: float
    train_date_range: list[str]
    val_date_range: list[str]
    test_date_range: list[str]
    serving_train_date_range: list[str]
    train_rows: int
    val_rows: int
    test_rows: int
    serving_train_rows: int
    spike_base_rate_pct: float
    spike_precision_pct: float
    spike_recall_pct: float
    f_beta_score: float
    flagged_count: int
    brier_score: float
    brier_skill_score: float
    ece_pct: float
    metrics: RankingMetrics
    baselines: dict[str, RankingMetrics]
    feature_importances: dict[str, float]
    lift_buckets: list[LiftBucket]
    calibration_bins: list[CalibrationBin]
    fee_presets: list[FeePresetSummary]
    entry_price_tiers: list[PriceTierSummary]


class CardMarketSummary(BaseModel):
    uuid: str
    name: str
    set_code: str
    collector_number: str | None = None


class CardSearchResult(BaseModel):
    uuid: str
    name: str
    set_code: str
    collector_number: str | None = None
    finish: str
    current_price: float
    spike_prob: float
