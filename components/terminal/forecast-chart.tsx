'use client'

import { useId } from 'react'
import type { ChartGeometry } from '@/lib/chart-geometry'
import { usd } from '@/lib/format'

interface ForecastChartProps {
  geometry: ChartGeometry
  hasPoints: boolean
  showBands: boolean
}

export function ForecastChart({ geometry, hasPoints, showBands }: ForecastChartProps) {
  const gradientId = useId()

  if (!hasPoints) {
    return (
      <div className="flex h-full items-center justify-center text-[11px] text-dim">
        Select an asset from the Market Spread Book to inspect quantitative forecasts.
      </div>
    )
  }

  const {
    dims: { width, height, padLeft, padRight, padTop, padBottom },
    nowX,
    historyLinePath,
    sma7LinePath,
    forecastLinePath,
    coneOuterPolygon,
    coneInnerPolygon,
    yTicks,
    xTicks,
  } = geometry

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="h-full w-full select-none"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.35" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.05" />
        </linearGradient>
      </defs>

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
            className="fill-dim text-[9.5px] font-mono tnum"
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
            y={height - padBottom + 14}
            textAnchor="middle"
            className="fill-dim text-[9px] font-mono uppercase"
          >
            {date}
          </text>
        </g>
      ))}

      {/* ASOF NOW Vertical Epoch Guard Line */}
      <g>
        <line
          x1={nowX}
          y1={padTop - 10}
          x2={nowX}
          y2={height - padBottom}
          stroke="var(--accent)"
          strokeDasharray="3 3"
          strokeWidth={1.2}
        />
        <text
          x={nowX}
          y={padTop - 14}
          textAnchor="middle"
          className="fill-accent text-[9px] font-bold uppercase tracking-wider"
        >
          TODAY
        </text>
      </g>

      {/* ±MAE & ±0.5 MAE Forward Uncertainty Cones (HQ-05 placeholder) */}
      {showBands && coneOuterPolygon && (
        <polygon points={coneOuterPolygon} fill={`url(#${gradientId})`} />
      )}
      {showBands && coneInnerPolygon && (
        <polygon points={coneInnerPolygon} fill="var(--accent)" opacity={0.12} />
      )}

      {sma7LinePath && (
        <path
          d={sma7LinePath}
          fill="none"
          stroke="var(--sma7)"
          strokeWidth={1.2}
          opacity={0.7}
        />
      )}
      {historyLinePath && (
        <path d={historyLinePath} fill="none" stroke="var(--foreground)" strokeWidth={1.8} />
      )}
      {forecastLinePath && (
        <path
          d={forecastLinePath}
          fill="none"
          stroke="var(--forecast)"
          strokeWidth={1.8}
          strokeDasharray="4 3"
        />
      )}
    </svg>
  )
}