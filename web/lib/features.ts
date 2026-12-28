import { pct } from './format'

export const FEATURE_LABELS: Record<string, string> = {
  volatility_14d: '14D Volatility',
  price_vs_sma7_pct: 'vs SMA-7',
  daily_return_pct: 'Daily Return',
  slope_3obs_pct_per_day: '3-Obs Slope',
  sma_ratio: 'SMA-7 / SMA-30',
  vendor_delta_7d: 'Vendor Δ (7D)',
  bid_ask_spread_ratio: 'Buylist Spread',
  spread_velocity_7d: 'Gap change (7D)',
  is_foil: 'Foil / Etched',
  rarity_score: 'Rarity',
}

export const FEATURE_TOOLTIPS: Record<string, string> = {
  bid_ask_spread_ratio:
    "Retail vs. buylist gap. Negative means Card Kingdom's buylist is higher than TCGplayer retail.",
  spread_velocity_7d: '7-day change in the retail vs. buylist gap (percentage points).',
}

const RARITY_FALLBACK: Record<number, string> = {
  4: 'Mythic',
  3: 'Rare',
  2: 'Uncommon',
  1: 'Common',
  0: 'Other',
}

export function formatRarity(rarity: string | null | undefined): string {
  if (!rarity) return 'Unknown'
  const clean = rarity.trim()
  if (!clean) return 'Unknown'
  return clean.charAt(0).toUpperCase() + clean.slice(1).toLowerCase()
}

export function formatFeatureValue(key: string, value: number | null, rarity?: string): string {
  if (key === 'rarity_score' && rarity) return formatRarity(rarity)
  if (value == null || !Number.isFinite(value)) return '—'
  switch (key) {
    case 'volatility_14d':
      return `${value.toFixed(2)}%`
    case 'price_vs_sma7_pct':
    case 'daily_return_pct':
      return pct(value)
    case 'slope_3obs_pct_per_day': {
      const abs = Math.abs(value).toFixed(2)
      const sign = abs === '0.00' ? '' : value > 0 ? '+' : '−'
      return `${sign}${abs}%/d`
    }
    case 'sma_ratio':
      return `${value.toFixed(3)}x`
    case 'vendor_delta_7d': {
      const delta = Math.round(value)
      return delta > 0 ? `+${delta}` : delta < 0 ? `−${Math.abs(delta)}` : '0'
    }
    case 'is_foil':
      return value >= 1 ? 'Yes' : 'No'
    case 'bid_ask_spread_ratio':
      return pct(value * 100, false)
    case 'spread_velocity_7d': {
      const pts = value * 100
      const abs = Math.abs(pts).toFixed(1)
      const sign = abs === '0.0' ? '' : pts > 0 ? '+' : '−'
      return `${sign}${abs} pts`
    }
    case 'rarity_score':
      return RARITY_FALLBACK[Math.round(value)] ?? String(value)
    default:
      return value.toFixed(3)
  }
}
