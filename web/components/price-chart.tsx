'use client'

import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import {
  buildChartGeometry,
  buildTimeSeries,
  DEFAULT_CHART_SIZE,
  findNearestPointIndex,
  type ChartSize,
} from '@/lib/chart'
import { usd } from '@/lib/format'
import type { PriceHistoryPoint } from '@/lib/types'

interface PriceChartProps {
  history: PriceHistoryPoint[]
  hasSelection?: boolean
  isLoading?: boolean
  hasError?: boolean
}

function emptyChartMessage(hasSelection: boolean, isLoading: boolean, hasError: boolean): string {
  if (!hasSelection) {
    return 'Select a card from the watchlist to inspect its price history.'
  }
  if (isLoading) {
    return 'Loading historical price series…'
  }
  return hasError
    ? 'Unable to load historical price series.'
    : 'No historical price series available for this finish.'
}

export function PriceChart({
  history,
  hasSelection = false,
  isLoading = false,
  hasError = false,
}: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState<ChartSize>(DEFAULT_CHART_SIZE)
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect
      if (!rect) return
      const width = Math.max(240, Math.round(rect.width))
      const height = Math.max(160, Math.round(rect.height))
      setSize((prev) => (prev.width === width && prev.height === height ? prev : { width, height }))
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const points = useMemo(() => buildTimeSeries(history), [history])
  const geometry = useMemo(() => buildChartGeometry(points, size), [points, size])
  const isEmpty = points.length === 0

  const {
    dims: { width, height, padLeft, padRight, padTop, padBottom },
    plottedPoints,
    historyLinePath,
    singleHistoryPoint,
    sma7LinePath,
    yTicks,
    xTicks,
  } = geometry

  const hovered =
    hoverIndex != null && hoverIndex < plottedPoints.length ? plottedPoints[hoverIndex] : null
  const tooltipShift =
    hovered && hovered.x > Math.min(width * 0.65, width - 160)
      ? '-translate-x-[calc(100%+12px)]'
      : 'translate-x-[12px]'

  const handlePointerMove = (e: PointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    if (rect.width <= 0) return
    const svgX = ((e.clientX - rect.left) / rect.width) * width
    setHoverIndex(findNearestPointIndex(plottedPoints, svgX))
  }

  return (
    <div
      ref={containerRef}
      className={
        isEmpty
          ? 'flex min-h-0 flex-1 items-center justify-center p-4 text-sm text-dim'
          : 'relative min-h-0 w-full flex-1 overflow-hidden'
      }
    >
      {isEmpty ? (
        emptyChartMessage(hasSelection, isLoading, hasError)
      ) : (
        <>
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="absolute inset-0 h-full w-full select-none"
            role="img"
            aria-label="Historical price and 7-day moving average chart"
            onPointerMove={handlePointerMove}
            onPointerLeave={() => setHoverIndex(null)}
            onPointerCancel={() => setHoverIndex(null)}
          >
            {yTicks.map(({ price, y }, i) => (
              <g key={`ytick-${i}`}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--border)"
                  strokeDasharray="2 3"
                  strokeWidth={0.7}
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="fill-dim font-mono text-[12px] tabular-nums"
                >
                  {usd(price, { compact: true })}
                </text>
              </g>
            ))}

            {xTicks.map(({ date, x }, i) => (
              <g key={`xtick-${i}`}>
                <line
                  x1={x}
                  y1={padTop}
                  x2={x}
                  y2={height - padBottom}
                  stroke="var(--border)"
                  strokeDasharray="2 4"
                  strokeWidth={0.5}
                />
                <text
                  x={x}
                  y={height - padBottom + 18}
                  textAnchor="middle"
                  className="fill-dim font-mono text-[12px]"
                >
                  {date}
                </text>
              </g>
            ))}

            {sma7LinePath && (
              <path
                d={sma7LinePath}
                fill="none"
                stroke="var(--sma7)"
                strokeWidth={1.5}
                opacity={0.8}
              />
            )}
            {singleHistoryPoint ? (
              <circle
                cx={singleHistoryPoint.x.toFixed(1)}
                cy={singleHistoryPoint.y.toFixed(1)}
                r={3.5}
                fill="var(--foreground)"
              />
            ) : (
              historyLinePath && (
                <path d={historyLinePath} fill="none" stroke="var(--foreground)" strokeWidth={2} />
              )
            )}

            {hovered && (
              <g>
                <line
                  x1={hovered.x}
                  y1={padTop}
                  x2={hovered.x}
                  y2={height - padBottom}
                  stroke="var(--border-strong)"
                  strokeDasharray="3 3"
                  strokeWidth={1}
                />
                {hovered.smaY != null && (
                  <circle
                    cx={hovered.x}
                    cy={hovered.smaY}
                    r={3.5}
                    fill="var(--sma7)"
                    stroke="var(--background)"
                    strokeWidth={1.5}
                  />
                )}
                <circle
                  cx={hovered.x}
                  cy={hovered.y}
                  r={4}
                  fill="var(--foreground)"
                  stroke="var(--background)"
                  strokeWidth={1.5}
                />
              </g>
            )}
          </svg>

          {hovered && (
            <div
              className={`pointer-events-none absolute rounded-sm border border-border-strong bg-surface-2/95 px-2.5 py-1.5 text-xs shadow-lg ${tooltipShift}`}
              style={{
                left: `${(hovered.x / width) * 100}%`,
                top: `${Math.max(8, Math.min(height - 76, hovered.y - 24))}px`,
              }}
            >
              <div className="font-semibold text-foreground">{hovered.point.date}</div>
              <div className="mt-0.5 tabular-nums text-foreground">
                Price: <span className="font-semibold">{usd(hovered.point.price)}</span>
              </div>
              <div className="tabular-nums text-muted-foreground">
                SMA-7: {hovered.point.sma7 != null ? usd(hovered.point.sma7) : '—'}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
