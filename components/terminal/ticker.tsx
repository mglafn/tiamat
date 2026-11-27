'use client'

import { useMemo } from 'react'
import { useArbitrage } from '@/lib/hooks'
import { displayName, pct, usd } from '@/lib/format'
import { DISPLAY_THRESHOLDS } from '@/lib/policy'

export function Ticker() {
  const { rows } = useArbitrage(0, 'all')

  const items = useMemo(
    () =>
      rows.slice(0, DISPLAY_THRESHOLDS.TICKER_ITEMS).map((r) => ({
        uuid: r.uuid,
        label: r.set_code ? `${displayName(r)} (${r.set_code})` : displayName(r),
        pct: r.spread_pct,
        price: r.ck_price,
      })),
    [rows]
  )

  if (items.length === 0) {
    return <div className="h-7 border-b border-border bg-panel" />
  }

  // Duplicate items array for seamless CSS marquee looping
  const doubled = [...items, ...items]

  return (
    <div className="relative flex h-7 items-center overflow-hidden border-b border-border bg-panel">
      <span className="z-10 flex h-full shrink-0 items-center border-r border-border-strong bg-surface-2 px-2.5 text-[10px] font-semibold uppercase tracking-widest text-accent">
        TICKER
      </span>

      <div className="flex w-max shrink-0 animate-ticker whitespace-nowrap">
        {doubled.map((item, i) => (
          <span
            key={`${item.uuid}-${i}`}
            className="flex shrink-0 items-center gap-1.5 px-4 text-[11px]"
          >
            <span className="text-muted-foreground">{item.label}</span>
            <span className={item.pct >= 0 ? 'text-up font-semibold' : 'text-down font-semibold'}>
              {pct(item.pct)}
            </span>
            <span className="tnum text-dim">{usd(item.price, { compact: true })}</span>
            <span className="text-border-strong pl-2">|</span>
          </span>
        ))}
      </div>
    </div>
  )
}