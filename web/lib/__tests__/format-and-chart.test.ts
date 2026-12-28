import { describe, expect, it } from 'vitest'
import { buildChartGeometry, buildTimeSeries, findNearestPointIndex } from '../chart'
import { formatFeatureValue } from '../features'
import { displayName, pct, shortUuid, usd } from '../format'
import type { PriceHistoryPoint } from '../types'

describe('format helpers', () => {
  it('formats currency, compact currency, percentages, identifiers, and spreads', () => {
    expect(usd(1234.5)).toBe('$1,234.50')
    expect(usd(1234.5, { compact: true })).toBe('$1.23K')
    expect(usd(-1)).toBe('−$1.00')
    expect(usd(-1234.5, { compact: true })).toBe('−$1.23K')
    expect(usd(null)).toBe('—')
    expect(pct(9.49)).toBe('+9.49%')
    expect(pct(-15, true)).toBe('−15.00%')
    expect(pct(9.49, false)).toBe('9.49%')
    expect(usd(-0.001)).toBe('$0.00')
    expect(pct(-0.001)).toBe('0.00%')
    expect(shortUuid('12345678-abcd-efgh')).toBe('1234-efgh')
    expect(displayName({ uuid: '12345678-abcd-efgh', name: 'Black Lotus' })).toBe('Black Lotus')
    expect(displayName({ uuid: '12345678-abcd-efgh', name: '12345678-abcd-efgh' })).toBe(
      '1234-efgh',
    )
    expect(formatFeatureValue('bid_ask_spread_ratio', 0.6964)).toBe('69.64%')
    expect(formatFeatureValue('bid_ask_spread_ratio', -0.1228)).toBe('−12.28%')
  })
})

describe('buildTimeSeries and buildChartGeometry', () => {
  it('handles empty inputs', () => {
    expect(buildTimeSeries([])).toEqual([])
    const geom = buildChartGeometry([])
    expect(geom.historyLinePath).toBe('')
    expect(geom.sma7LinePath).toBe('')
    expect(geom.yTicks).toHaveLength(5)
    expect(geom.xTicks).toEqual([])
  })

  it('uses clean dollar increments and respects container dimensions', () => {
    const points = buildTimeSeries([
      { price_date: '2026-09-14', price: 0.91, sma_7: 0.95 },
      { price_date: '2026-09-15', price: 1.55, sma_7: 1.1 },
    ])
    const geom = buildChartGeometry(points, { width: 640, height: 320 })
    expect(geom.dims.width).toBe(640)
    expect(geom.dims.height).toBe(320)
    expect(geom.yTicks.map((tick) => tick.price)).toEqual([0.8, 1.0, 1.2, 1.4, 1.6, 1.8])
    expect(geom.historyLinePath.startsWith('M ')).toBe(true)
    expect(geom.sma7LinePath.startsWith('M ')).toBe(true)
  })

  it('exposes plotted points for hover lookup and handles single-point series', () => {
    const single: PriceHistoryPoint[] = [{ price_date: '2026-09-15', price: 10.0, sma_7: 10.0 }]
    const singleGeom = buildChartGeometry(buildTimeSeries(single))
    expect(singleGeom.singleHistoryPoint).not.toBeNull()
    expect(singleGeom.plottedPoints).toHaveLength(1)
    expect(findNearestPointIndex(singleGeom.plottedPoints, 999)).toBe(0)
    expect(findNearestPointIndex([], 100)).toBeNull()

    const series: PriceHistoryPoint[] = [
      { price_date: '2026-09-14', price: 10.0, sma_7: 10.0 },
      { price_date: '2026-09-15', price: 12.0, sma_7: 11.0 },
    ]
    const geom = buildChartGeometry(buildTimeSeries(series))
    expect(findNearestPointIndex(geom.plottedPoints, geom.plottedPoints[0].x)).toBe(0)
    expect(findNearestPointIndex(geom.plottedPoints, geom.plottedPoints[1].x)).toBe(1)
  })
})
