/**
 * web/lib/chart.ts
 * ----------------
 * Historical price and SMA-7 SVG geometry sized to its container.
 */

import type { PriceHistoryPoint } from './types'

export interface ChartPoint {
  day: number
  date: string
  price: number
  sma7: number | null
}

export interface ChartSize {
  width: number
  height: number
}

interface ChartDimensions extends ChartSize {
  padLeft: number
  padRight: number
  padTop: number
  padBottom: number
}

export const DEFAULT_CHART_SIZE: ChartSize = { width: 800, height: 380 }

export interface PlottedPoint {
  x: number
  y: number
  smaY: number | null
  point: ChartPoint
}

export interface ChartGeometry {
  dims: ChartDimensions
  plottedPoints: PlottedPoint[]
  historyLinePath: string
  singleHistoryPoint: { x: number; y: number } | null
  sma7LinePath: string
  yTicks: { price: number; y: number }[]
  xTicks: { date: string; x: number }[]
}

const ONE_DAY_MS = 24 * 60 * 60 * 1000
const PRICE_FLOOR_USD = 0.01

function roundCents(value: number): number {
  return Math.round(value * 100) / 100
}

function nicePriceStep(range: number, tickCount: number): number {
  const rawStep = range / (tickCount - 1)
  const magnitude = 10 ** Math.floor(Math.log10(rawStep))
  const fraction = rawStep / magnitude
  const niceFraction =
    fraction <= 1.25 ? 1 : fraction <= 2.2 ? 2 : fraction <= 3 ? 2.5 : fraction <= 6 ? 5 : 10
  return Math.max(0.01, niceFraction * magnitude)
}

function parseLocalNoon(dateStr: string): Date {
  return new Date(dateStr.includes('T') ? dateStr : `${dateStr}T12:00:00`)
}

function formatDate(dateStr: string): string {
  const d = parseLocalNoon(dateStr)
  return Number.isNaN(d.getTime())
    ? dateStr
    : d.toLocaleDateString('en-US', { month: 'short', day: '2-digit' })
}

export function buildTimeSeries(history: PriceHistoryPoint[]): ChartPoint[] {
  if (!history || history.length === 0) return []
  const lastTime = parseLocalNoon(history[history.length - 1].price_date).getTime()
  return history.map((pt) => ({
    day: Math.round((parseLocalNoon(pt.price_date).getTime() - lastTime) / ONE_DAY_MS),
    date: formatDate(pt.price_date),
    price: pt.price,
    sma7: pt.sma_7 ?? null,
  }))
}

function toSvgPath(
  points: readonly ChartPoint[],
  getX: (day: number) => number,
  getY: (price: number) => number,
  getValue: (p: ChartPoint) => number,
): string {
  if (points.length === 0) return ''
  return points
    .map(
      (p, i) => `${i === 0 ? 'M' : 'L'} ${getX(p.day).toFixed(1)} ${getY(getValue(p)).toFixed(1)}`,
    )
    .join(' ')
}

export function buildChartGeometry(
  points: readonly ChartPoint[],
  size: ChartSize = DEFAULT_CHART_SIZE,
): ChartGeometry {
  const dims: ChartDimensions = {
    width: Math.max(240, size.width),
    height: Math.max(160, size.height),
    padLeft: 68,
    padRight: 20,
    padTop: 18,
    padBottom: 32,
  }
  const { width, height, padLeft, padRight, padTop, padBottom } = dims
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  let minP = 0
  let maxP = 100
  let minDay = -30
  let maxDay = 0

  if (points.length > 0) {
    const prices: number[] = []
    for (const p of points) {
      if (p.price > 0) prices.push(p.price)
      if (p.sma7 != null && p.sma7 > 0) prices.push(p.sma7)
    }
    const rawMin = prices.length > 0 ? Math.min(...prices) : 1
    const rawMax = prices.length > 0 ? Math.max(...prices) : 100
    const margin = (rawMax - rawMin) * 0.12 || rawMax * 0.1 || 1.0
    minP = Math.max(PRICE_FLOOR_USD, rawMin - margin)
    maxP = rawMax + margin
    minDay = Math.min(...points.map((p) => p.day))
    maxDay = Math.max(...points.map((p) => p.day))
  }

  const yTickCount = 5
  const yStep = nicePriceStep(maxP - minP || 1, yTickCount)
  const gridMin = Math.floor(minP / yStep) * yStep
  minP = points.length > 0 ? Math.max(PRICE_FLOOR_USD, gridMin) : gridMin
  maxP = Math.ceil(maxP / yStep) * yStep
  const pRange = maxP - minP || 1
  const dRange = maxDay - minDay || 1

  const getX = (day: number) =>
    maxDay === minDay ? padLeft + plotW / 2 : padLeft + ((day - minDay) / dRange) * plotW
  const getY = (price: number) => padTop + (1 - (price - minP) / pRange) * plotH

  const yTicks = Array.from({ length: Math.round((maxP - gridMin) / yStep) + 1 }, (_, i) => {
    const tickVal = roundCents(gridMin + i * yStep)
    const price = points.length > 0 && tickVal <= 0 ? PRICE_FLOOR_USD : tickVal
    return { price, y: getY(price) }
  }).filter((tick, i, arr) => i === 0 || tick.price > arr[i - 1].price)

  const rawXTicks = points
    .filter((p) => p.day === minDay || p.day === maxDay || p.day % 10 === 0)
    .map((p) => ({ day: p.day, date: p.date, x: getX(p.day) }))
  const xTicks: { date: string; x: number }[] = []
  for (const tick of rawXTicks) {
    const prev = xTicks[xTicks.length - 1]
    if (prev && tick.x - prev.x < 56) {
      if (tick.day === maxDay) xTicks[xTicks.length - 1] = { date: tick.date, x: tick.x }
      continue
    }
    xTicks.push({ date: tick.date, x: tick.x })
  }

  const singleHistoryPoint =
    points.length === 1 ? { x: getX(points[0].day), y: getY(points[0].price) } : null
  const plottedPoints: PlottedPoint[] = points.map((p) => ({
    x: getX(p.day),
    y: getY(p.price),
    smaY: p.sma7 != null ? getY(p.sma7) : null,
    point: p,
  }))

  return {
    dims,
    plottedPoints,
    historyLinePath: toSvgPath(points, getX, getY, (p) => p.price),
    singleHistoryPoint,
    sma7LinePath: toSvgPath(
      points.filter((p) => p.sma7 != null),
      getX,
      getY,
      (p) => p.sma7!,
    ),
    yTicks,
    xTicks,
  }
}

export function findNearestPointIndex(
  plottedPoints: readonly PlottedPoint[],
  svgX: number,
): number | null {
  if (plottedPoints.length === 0) return null
  let bestIdx = 0
  let bestDist = Math.abs(plottedPoints[0].x - svgX)
  for (let i = 1; i < plottedPoints.length; i++) {
    const dist = Math.abs(plottedPoints[i].x - svgX)
    if (dist < bestDist) {
      bestDist = dist
      bestIdx = i
    }
  }
  return bestIdx
}
