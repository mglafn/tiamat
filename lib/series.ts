/**
 * lib/series.ts
 * -------------
 * Historical series alignment and illustrative ±MAE forward cone projection (HQ-05 placeholder).
 */

import type { PredictionResponse, PriceHistoryPoint } from './types'

export interface DriftPoint {
  day: number
  date: string
  actual: number | null
  sma7: number | null
  forecast: number | null
  /** Illustrative ±MAE * sqrt(k / 7) outer visual cone (not a calibrated interval). */
  coneOuterHi: number | null
  coneOuterLo: number | null
  /** Illustrative ±0.5 MAE * sqrt(k / 7) inner visual cone (not a 1σ interval). */
  coneInnerHi: number | null
  coneInnerLo: number | null
  dailyReturnPct: number | null
}

export interface SeriesStats {
  realizedVol: number
  lastClose: number
  /** Unitless daily mean-return to daily-volatility ratio (mean / sigma). */
  meanOverSigma: number
}

const FWD_DAYS = 7
const ONE_DAY_MS = 24 * 60 * 60 * 1000
const PRICE_FLOOR_USD = 0.01

function roundCents(value: number): number {
  return Math.round(value * 100) / 100
}

function parseLocalNoon(dateStr: string): Date {
  return new Date(dateStr.includes('T') ? dateStr : `${dateStr}T12:00:00`)
}

function shortDate(d: Date): string {
  return d.toLocaleDateString('en-US', { month: 'short', day: '2-digit' })
}

function formatDate(dateStr: string): string {
  const d = parseLocalNoon(dateStr)
  return Number.isNaN(d.getTime()) ? dateStr : shortDate(d)
}

export function buildTimeSeries(
  history: PriceHistoryPoint[],
  forecast: PredictionResponse | null
): { points: DriftPoint[]; stats: SeriesStats } {
  if (!history || history.length === 0) {
    return {
      points: [],
      stats: {
        realizedVol: 0,
        lastClose: 0,
        meanOverSigma: 0,
      },
    }
  }

  const lastHistoricalPoint = history[history.length - 1]
  const anchorTime = parseLocalNoon(lastHistoricalPoint.price_date).getTime()
  const currentPrice = forecast?.current_price ?? lastHistoricalPoint.price

  const prices = history.map((h) => h.price)
  const returns = prices.map((p, i) => (i === 0 ? 0 : (p - prices[i - 1]) / prices[i - 1]))
  const meanRet = returns.reduce((a, b) => a + b, 0) / returns.length
  const varRet = returns.reduce((a, b) => a + (b - meanRet) ** 2, 0) / returns.length
  const dailyVol = Math.sqrt(varRet)
  const realizedVol = dailyVol * Math.sqrt(252) * 100
  const meanOverSigma = dailyVol > 0 ? meanRet / dailyVol : 0

  const points: DriftPoint[] = history.map((pt, i) => {
    const pointTime = parseLocalNoon(pt.price_date).getTime()
    const day = Math.round((pointTime - anchorTime) / ONE_DAY_MS)
    const isAnchor = day === 0

    return {
      day,
      date: formatDate(pt.price_date),
      actual: pt.price,
      sma7: pt.sma_7 ?? null,
      forecast: isAnchor ? currentPrice : null,
      coneOuterHi: isAnchor ? currentPrice : null,
      coneOuterLo: isAnchor ? currentPrice : null,
      coneInnerHi: isAnchor ? currentPrice : null,
      coneInnerLo: isAnchor ? currentPrice : null,
      dailyReturnPct: pt.daily_return_pct ?? returns[i] * 100,
    }
  })

  // Forward trajectory with illustrative ±MAE * sqrt(k / 7) visual cone (not a CQR interval)
  if (forecast && forecast.predicted_7d_price != null) {
    const target = forecast.predicted_7d_price
    const mae = Math.max(PRICE_FLOOR_USD, forecast.model_mae)
    const anchorDate = parseLocalNoon(lastHistoricalPoint.price_date)

    for (let k = 1; k <= FWD_DAYS; k++) {
      const fwdDate = new Date(anchorDate)
      fwdDate.setDate(fwdDate.getDate() + k)

      const t = k / FWD_DAYS
      const interpolatedPrice = currentPrice + (target - currentPrice) * t
      const bandOuter = mae * Math.sqrt(t)
      const bandInner = mae * 0.5 * Math.sqrt(t)

      points.push({
        day: k,
        date: shortDate(fwdDate),
        actual: null,
        sma7: null,
        forecast: roundCents(interpolatedPrice),
        coneOuterHi: roundCents(interpolatedPrice + bandOuter),
        coneOuterLo: Math.max(PRICE_FLOOR_USD, roundCents(interpolatedPrice - bandOuter)),
        coneInnerHi: roundCents(interpolatedPrice + bandInner),
        coneInnerLo: Math.max(PRICE_FLOOR_USD, roundCents(interpolatedPrice - bandInner)),
        dailyReturnPct: null,
      })
    }
  }

  return {
    points,
    stats: {
      realizedVol,
      lastClose: currentPrice,
      meanOverSigma,
    },
  }
}