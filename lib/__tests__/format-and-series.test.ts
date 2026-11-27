import { describe, expect, it } from 'vitest'
import { pct, shortUuid, signedUsd, usd } from '../format'
import { buildTimeSeries } from '../series'
import type { PredictionResponse, PriceHistoryPoint } from '../types'

describe('format helpers', () => {
  it('formats currency, compact currency, percentages, and identifiers', () => {
    expect(usd(1234.5)).toBe('$1,234.50')
    expect(usd(1234.5, { compact: true })).toBe('$1.23K')
    expect(usd(-1)).toBe('$-1.00')
    expect(usd(null)).toBe('—')
    expect(pct(9.49)).toBe('+9.49%')
    expect(pct(-15, true)).toBe('-15.00%')
    expect(pct(9.49, false)).toBe('9.49%')
    expect(signedUsd(5.5)).toBe('+$5.50')
    expect(signedUsd(-5.5)).toBe('−$5.50')
    expect(shortUuid('12345678-abcd-efgh')).toBe('1234-efgh')
  })
})

describe('buildTimeSeries', () => {
  it('handles empty history', () => {
    expect(buildTimeSeries([], null)).toEqual({
      points: [],
      stats: { realizedVol: 0, lastClose: 0, meanOverSigma: 0 },
    })
  })

  it('anchors historical series and projects 7-day ±MAE cone', () => {
    const history: PriceHistoryPoint[] = [
      { price_date: '2026-09-13', price: 10.0, sma_7: 10.0, sma_30: 10.0, daily_return_pct: 0.0 },
      { price_date: '2026-09-14', price: 10.0, sma_7: 10.0, sma_30: 10.0, daily_return_pct: 0.0 },
      { price_date: '2026-09-15', price: 10.0, sma_7: 10.0, sma_30: 10.0, daily_return_pct: 0.0 },
    ]
    const forecast: PredictionResponse = {
      uuid: 'uuid-a',
      vendor: 'consensus',
      finish: 'normal',
      current_price: 10.0,
      predicted_7d_price: 17.0,
      predicted_gain_pct: 70.0,
      model_mae: 1.4,
      move_prob: 0.9,
      cqr_lpb: -5.0,
      price_decay_velocity_3d: 0.2,
      amihud_illiquidity_30d: 0.0,
      directional_accuracy_pct: null,
      expected_net_payout: 13.7,
      net_expected_roi_pct: 25.55,
      is_dead_zone_clamped: false,
      kappa_risk: 0.985,
      allocated_kelly_units: 4,
      is_defensive_vetoed: false,
      veto_reasons: [],
    }

    const { points, stats } = buildTimeSeries(history, forecast)
    expect(stats).toEqual({ realizedVol: 0, lastClose: 10.0, meanOverSigma: 0 })
    expect(points).toHaveLength(10)
    expect(points[2]).toMatchObject({
      day: 0,
      actual: 10.0,
      forecast: 10.0,
      coneOuterHi: 10.0,
      coneOuterLo: 10.0,
    })
    expect(points[9]).toMatchObject({
      day: 7,
      actual: null,
      forecast: 17.0,
      coneOuterHi: 18.4,
      coneOuterLo: 15.6,
    })
  })
})