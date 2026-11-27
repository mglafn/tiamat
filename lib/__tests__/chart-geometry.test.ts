import { describe, expect, it } from 'vitest'
import { buildChartGeometry } from '../chart-geometry'
import { buildTimeSeries } from '../series'
import type { PredictionResponse, PriceHistoryPoint } from '../types'

describe('buildChartGeometry', () => {
  it('returns empty paths and default ticks for empty points', () => {
    const geom = buildChartGeometry([])
    expect(geom.historyLinePath).toBe('')
    expect(geom.sma7LinePath).toBe('')
    expect(geom.forecastLinePath).toBe('')
    expect(geom.coneOuterPolygon).toBe('')
    expect(geom.coneInnerPolygon).toBe('')
    expect(geom.yTicks).toHaveLength(5)
    expect(geom.xTicks).toEqual([])
    expect(geom.nowX).toBeGreaterThan(geom.dims.padLeft)
  })

  it('builds SVG line paths and forward uncertainty polygons', () => {
    const history: PriceHistoryPoint[] = [
      { price_date: '2026-09-14', price: 10.0, sma_7: 9.8, sma_30: 10.0, daily_return_pct: 0.0 },
      { price_date: '2026-09-15', price: 10.5, sma_7: 10.1, sma_30: 10.0, daily_return_pct: 5.0 },
    ]
    const forecast: PredictionResponse = {
      uuid: 'uuid-a',
      vendor: 'consensus',
      finish: 'normal',
      current_price: 10.5,
      predicted_7d_price: 15.0,
      predicted_gain_pct: 42.86,
      model_mae: 1.2,
      move_prob: 0.85,
      cqr_lpb: -4.0,
      price_decay_velocity_3d: 0.1,
      amihud_illiquidity_30d: 0.0,
      directional_accuracy_pct: null,
      expected_net_payout: 11.95,
      net_expected_roi_pct: 9.49,
      is_dead_zone_clamped: false,
      kappa_risk: 0.985,
      allocated_kelly_units: 4,
      is_defensive_vetoed: false,
      veto_reasons: [],
    }

    const { points } = buildTimeSeries(history, forecast)
    const geom = buildChartGeometry(points)

    expect(geom.historyLinePath.startsWith('M ')).toBe(true)
    expect(geom.sma7LinePath.startsWith('M ')).toBe(true)
    expect(geom.forecastLinePath.startsWith('M ')).toBe(true)
    expect(geom.coneOuterPolygon.split(' ')).toHaveLength(16)
    expect(geom.coneInnerPolygon.split(' ')).toHaveLength(16)
    expect(geom.yTicks).toHaveLength(5)
    expect(geom.xTicks.map((t) => t.x)).toContain(geom.nowX)
  })
})