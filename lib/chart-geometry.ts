import type { DriftPoint } from './series'

export interface ChartDimensions {
  width: number
  height: number
  padLeft: number
  padRight: number
  padTop: number
  padBottom: number
}

export const DEFAULT_CHART_DIMS: ChartDimensions = {
  width: 800,
  height: 380,
  padLeft: 60,
  padRight: 30,
  padTop: 35,
  padBottom: 45,
}

export interface ChartTickY {
  price: number
  y: number
}

export interface ChartTickX {
  date: string
  x: number
}

export interface ChartGeometry {
  dims: ChartDimensions
  nowX: number
  historyLinePath: string
  sma7LinePath: string
  forecastLinePath: string
  coneOuterPolygon: string
  coneInnerPolygon: string
  yTicks: ChartTickY[]
  xTicks: ChartTickX[]
}

function toSvgPath(
  points: readonly DriftPoint[],
  getX: (day: number) => number,
  getY: (price: number) => number,
  getValue: (p: DriftPoint) => number
): string {
  if (points.length === 0) return ''
  return points
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${getX(p.day).toFixed(1)} ${getY(getValue(p)).toFixed(1)}`)
    .join(' ')
}

function toSvgPolygon(
  points: readonly DriftPoint[],
  getX: (day: number) => number,
  getY: (price: number) => number,
  getUpper: (p: DriftPoint) => number,
  getLower: (p: DriftPoint) => number
): string {
  if (points.length <= 1) return ''
  const top = points.map((p) => `${getX(p.day).toFixed(1)},${getY(getUpper(p)).toFixed(1)}`)
  const bottom = points
    .slice()
    .reverse()
    .map((p) => `${getX(p.day).toFixed(1)},${getY(getLower(p)).toFixed(1)}`)
  return [...top, ...bottom].join(' ')
}

function computeDomain(points: readonly DriftPoint[]): {
  minP: number
  maxP: number
  minDay: number
  maxDay: number
} {
  if (points.length === 0) {
    return { minP: 0, maxP: 100, minDay: -30, maxDay: 7 }
  }

  const allPrices: number[] = []
  const allDays: number[] = []

  for (const p of points) {
    allDays.push(p.day)
    if (p.actual != null && p.actual > 0) allPrices.push(p.actual)
    if (p.sma7 != null && p.sma7 > 0) allPrices.push(p.sma7)
    if (p.coneOuterHi != null && p.coneOuterHi > 0) allPrices.push(p.coneOuterHi)
    if (p.coneOuterLo != null && p.coneOuterLo > 0) allPrices.push(p.coneOuterLo)
    if (p.forecast != null && p.forecast > 0) allPrices.push(p.forecast)
  }

  const rawMin = allPrices.length > 0 ? Math.min(...allPrices) : 1
  const rawMax = allPrices.length > 0 ? Math.max(...allPrices) : 100
  const margin = (rawMax - rawMin) * 0.12 || 1.0

  return {
    minP: Math.max(0.01, rawMin - margin),
    maxP: rawMax + margin,
    minDay: Math.min(...allDays),
    maxDay: Math.max(...allDays),
  }
}

export function buildChartGeometry(
  points: readonly DriftPoint[],
  dims: ChartDimensions = DEFAULT_CHART_DIMS
): ChartGeometry {
  const { width, height, padLeft, padRight, padTop, padBottom } = dims
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const { minP, maxP, minDay, maxDay } = computeDomain(points)
  const pRange = maxP - minP || 1
  const dRange = maxDay - minDay || 1

  const getX = (day: number) => padLeft + ((day - minDay) / dRange) * plotW
  const getY = (price: number) => padTop + (1 - (price - minP) / pRange) * plotH

  const yTickCount = 5
  const yStep = pRange / (yTickCount - 1)
  const yTicks = Array.from({ length: yTickCount }, (_, i) => {
    const price = minP + i * yStep
    return { price, y: getY(price) }
  })

  const xTicks = points
    .filter((p) => p.day % 10 === 0 || p.day === 0 || p.day === maxDay)
    .map((p) => ({ date: p.date, x: getX(p.day) }))

  return {
    dims,
    nowX: getX(0),
    historyLinePath: toSvgPath(
      points.filter((p) => p.day <= 0 && p.actual != null),
      getX,
      getY,
      (p) => p.actual!
    ),
    sma7LinePath: toSvgPath(
      points.filter((p) => p.day <= 0 && p.sma7 != null),
      getX,
      getY,
      (p) => p.sma7!
    ),
    forecastLinePath: toSvgPath(
      points.filter((p) => p.day >= 0 && p.forecast != null),
      getX,
      getY,
      (p) => p.forecast!
    ),
    coneOuterPolygon: toSvgPolygon(
      points.filter((p) => p.day >= 0 && p.coneOuterHi != null && p.coneOuterLo != null),
      getX,
      getY,
      (p) => p.coneOuterHi!,
      (p) => p.coneOuterLo!
    ),
    coneInnerPolygon: toSvgPolygon(
      points.filter((p) => p.day >= 0 && p.coneInnerHi != null && p.coneInnerLo != null),
      getX,
      getY,
      (p) => p.coneInnerHi!,
      (p) => p.coneInnerLo!
    ),
    yTicks,
    xTicks,
  }
}