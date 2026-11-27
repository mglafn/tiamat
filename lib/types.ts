export interface HealthCheck {
  status: string
  db_connected: boolean
  model_loaded: boolean
}

export interface CatalogCard {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
}

export interface CardVariant {
  uuid: string
  set_code: string
  collector_number?: string | null
  floor_price?: number | null
  edhrec_rank?: number | null
}

export interface PriceHistoryPoint {
  price_date: string
  price: number
  sma_7?: number | null
  sma_30?: number | null
  daily_return_pct?: number | null
}

export interface ArbitrageOpportunity {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
  price_date: string
  finish: string
  tcg_price: number
  ck_price: number
  price_spread: number
  spread_pct: number
}

export interface PredictionResponse {
  uuid: string
  vendor: string
  finish: string
  current_price: number
  predicted_7d_price: number
  predicted_gain_pct: number
  model_mae: number
  move_prob: number
  cqr_lpb: number
  price_decay_velocity_3d: number
  amihud_illiquidity_30d: number
  // Never populated by server; scheduled for removal in K-3
  directional_accuracy_pct?: number | null
  expected_net_payout: number
  net_expected_roi_pct: number
  is_dead_zone_clamped: boolean
  kappa_risk: number
  allocated_kelly_units: number
  is_defensive_vetoed: boolean
  veto_reasons: string[]
}

export interface CardMarketSummary {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
  edhrec_rank?: number | null
  latest_price_date?: string | null
  total_market_variants: number
  floor_price?: number | null
  avg_price?: number | null
  ceiling_price?: number | null
  primary_vendor?: string | null
  primary_finish?: string | null
  // Never populated by server; scheduled for removal in K-3
  predicted_7d_price?: number | null
  // Never populated by server; scheduled for removal in K-3
  predicted_gain_pct?: number | null
}

export interface CardSearchResult {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
  finish: string
  floor_price: number
  avg_price: number
  vendor_count: number
}

export type PairKey = `${string}:${string}`

export function pairKey(row: { uuid: string; finish: string }): PairKey {
  return `${row.uuid}:${row.finish}`
}

export type TerminalMode = 'NORMAL' | 'BATCH' | 'SEARCH'