'use client'

import type { WaterfallStep } from '@/lib/economics'
import { signedUsd, usd } from '@/lib/format'

const STEP_KIND_STYLE: Record<WaterfallStep['kind'], { stroke: string; valueClass: string }> = {
  start: { stroke: 'var(--accent)', valueClass: 'fill-foreground font-semibold' },
  fee: { stroke: 'var(--down)', valueClass: 'fill-down font-medium' },
  cost: { stroke: 'var(--warn)', valueClass: 'fill-warn font-medium' },
  risk: { stroke: 'var(--sma7)', valueClass: 'fill-down font-medium' },
  result: { stroke: 'var(--up)', valueClass: 'fill-foreground font-semibold' },
}

export function WaterfallChart({ steps }: { steps: WaterfallStep[] }) {
  const balances = steps.map((s) => s.balance)
  const max = Math.max(...balances, steps[0]?.delta ?? 0)
  const min = 0
  const range = Math.max(0.01, max - min)
  const rowH = 24
  const labelW = 118
  const barArea = 168
  const chartW = labelW + barArea + 62
  const height = steps.length * rowH + 4

  const toX = (v: number) => labelW + ((v - min) / range) * barArea

  return (
    <svg
      viewBox={`0 0 ${chartW} ${height}`}
      className="w-full"
      role="img"
      aria-label="Fee decomposition waterfall"
    >
      {steps.map((s, i) => {
        const prevBalance = i > 0 ? steps[i - 1].balance : 0
        const y = i * rowH + 4
        const isTerminal = s.kind === 'start' || s.kind === 'result'
        const x1 = isTerminal ? toX(0) : toX(Math.min(prevBalance, s.balance))
        const x2 = isTerminal ? toX(s.balance) : toX(Math.max(prevBalance, s.balance))

        const barY = y + 3
        const barH = rowH - 11
        const width = Math.max(1.5, x2 - x1)
        const style = STEP_KIND_STYLE[s.kind]

        return (
          <g key={s.key}>
            {!isTerminal && (
              <line
                x1={toX(prevBalance)}
                y1={y - rowH + 4 + (rowH - 11) / 2 + 3}
                x2={toX(prevBalance)}
                y2={barY + barH / 2}
                stroke="var(--border-strong)"
                strokeWidth={0.5}
                strokeDasharray="1 2"
              />
            )}
            <rect
              x={x1}
              y={barY}
              width={width}
              height={barH}
              fill={style.stroke}
              opacity={isTerminal ? 0.9 : 0.65}
              rx={1}
            />
            <text
              x={labelW - 6}
              y={barY + barH / 2 + 3}
              textAnchor="end"
              fontSize={8.5}
              className="fill-muted-foreground font-mono uppercase"
            >
              {s.label}
            </text>
            <text
              x={labelW + barArea + 6}
              y={barY + barH / 2 + 3}
              fontSize={8.5}
              className={`tnum font-mono ${style.valueClass}`}
            >
              {isTerminal ? usd(s.balance, { compact: true }) : signedUsd(s.delta)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}