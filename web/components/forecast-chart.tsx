'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  buildChartGeometry,
  buildTimeSeries,
  DEFAULT_CHART_SIZE,
  type ChartSize,
} from '@/lib/chart'
import { usd } from '@/lib/format'
import type { PriceHistoryPoint } from '@/lib/types'

interface ForecastChartProps {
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

export function ForecastChart({
  history,
  hasSelection = false,
  isLoading = false,
  hasError = false,
}: ForecastChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState<ChartSize>(DEFAULT_CHART_SIZE)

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
  const containerClassName = isEmpty
    ? 'flex min-h-0 flex-1 items-center justify-center text-[11px] text-dim'
    : 'min-h-0 flex-1 w-full overflow-hidden'

  const {
    dims: { width, height, padLeft, padRight, padTop, padBottom },
    asofX,
    historyLinePath,
    singleHistoryPoint,
    sma7LinePath,
    yTicks,
    xTicks,
  } = geometry

  return (
    <div ref={containerRef} className={containerClassName}>
      {isEmpty ? (
        emptyChartMessage(hasSelection, isLoading, hasError)
      ) : (
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-full w-full select-none"
          role="img"
          aria-label="Historical price and 7-day moving average chart"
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
                y={y + 3.5}
                textAnchor="end"
                className="fill-dim text-[9.5px] font-mono tabular-nums"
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
                y={height - padBottom + 16}
                textAnchor="middle"
                className="fill-dim text-[9px] font-mono uppercase"
              >
                {date}
              </text>
            </g>
          ))}

          <g>
            <line
              x1={asofX}
              y1={padTop - 8}
              x2={asofX}
              y2={height - padBottom}
              stroke="var(--accent)"
              strokeDasharray="3 3"
              strokeWidth={1.1}
            />
            <text
              x={asofX}
              y={padTop - 12}
              textAnchor="middle"
              className="fill-accent text-[9px] font-bold uppercase tracking-wider"
            >
              ASOF
            </text>
          </g>

          {sma7LinePath && (
            <path
              d={sma7LinePath}
              fill="none"
              stroke="var(--sma7)"
              strokeWidth={1.3}
              opacity={0.75}
            />
          )}
          {singleHistoryPoint ? (
            <circle
              cx={singleHistoryPoint.x.toFixed(1)}
              cy={singleHistoryPoint.y.toFixed(1)}
              r={3.2}
              fill="var(--foreground)"
            />
          ) : (
            historyLinePath && (
              <path d={historyLinePath} fill="none" stroke="var(--foreground)" strokeWidth={1.8} />
            )
          )}
        </svg>
      )}
    </div>
  )
}
