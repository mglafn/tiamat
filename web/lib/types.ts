export const FINISHES = ['normal', 'foil', 'etched'] as const
export type Finish = (typeof FINISHES)[number]

export const FINISH_FILTER_OPTIONS = ['all', ...FINISHES] as const
export type FinishFilter = (typeof FINISH_FILTER_OPTIONS)[number]

export interface HealthCheck {
  status: string
  db_connected: boolean
  model_loaded: boolean
  snapshot_date?: string | null
  snapshot_stale?: boolean
}

export interface PriceHistoryPoint {
  price_date: string
  price: number
  sma_7?: number | null
}

export interface SignalItem {
  uuid: string
  name: string
  set_code: string
  finish: Finish
  price_date: string
  current_price: number
  spike_prob: number
}

export interface PredictionResponse {
  uuid: string
  finish: Finish
  rarity: string
  asof_date: string
  is_stale: boolean
  current_price: number
  spike_prob: number
  spike_prob_threshold: number
  features: Record<string, number | null>
}

export interface LiftBucket {
  bucket: number
  label: string
  count: number
  prob_min: number
  prob_max: number
  mean_return_pct: number
  median_return_pct: number
  spike_rate_pct: number
}

export interface RankingMetrics {
  pr_auc: number
  top_20_pct: number
  top_5_pct: number
  top_2_pct: number
  top_1_pct: number
  top_100_per_day_pct: number
}

export interface CalibrationBin {
  label: string
  min_prob: number
  max_prob: number
  count: number
  pred_pct: number
  actual_pct: number
}

export interface FeePresetSummary {
  preset: string
  fee_pct: number
  flat_usd: number
  mean_return_pct: number
  win_rate_pct: number
}

export interface PriceTierSummary {
  tier: string
  count: number
  fee_presets: FeePresetSummary[]
}

export interface ModelInfoResponse {
  schema_version: number
  trained_at?: string | null
  spike_return_pct: number
  spike_prob_threshold: number
  f_beta_weight: number
  train_date_range: string[]
  val_date_range: string[]
  test_date_range: string[]
  serving_train_date_range: string[]
  train_rows: number
  val_rows: number
  test_rows: number
  serving_train_rows: number
  spike_base_rate_pct: number
  spike_precision_pct: number
  spike_recall_pct: number
  f_beta_score: number
  flagged_count: number
  brier_score: number
  brier_skill_score: number
  ece_pct: number
  metrics: RankingMetrics
  baselines: Record<string, RankingMetrics>
  feature_importances: Record<string, number>
  lift_buckets: LiftBucket[]
  calibration_bins: CalibrationBin[]
  fee_presets: FeePresetSummary[]
  entry_price_tiers: PriceTierSummary[]
}

export interface CardMarketSummary {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
}

export interface CardSearchResult {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
  finish: Finish
  current_price: number
}

export type SignalSort = 'spike_prob' | 'current_price'
