'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowUp, Download, Layers, Sparkles, Star } from 'lucide-react'
import { useArbitrage } from '@/lib/hooks'
import { computeStagedTotals } from '@/lib/economics'
import { FINISH_FILTER_OPTIONS, type FinishFilter } from '@/lib/finishes'
import { exportBlotterCsv } from '@/lib/csv'
import { displayName, pct, usd } from '@/lib/format'
import { isTypingTarget } from '@/lib/dom'
import { DISPLAY_THRESHOLDS } from '@/lib/policy'
import { pairKey, type ArbitrageOpportunity, type PairKey } from '@/lib/types'
import { PanelHeader, SegmentedControl } from './primitives'

const SPREAD_OPTIONS = [0, 2.5, 5, 10, 20] as const
const SPREAD_SEGMENT_OPTIONS = SPREAD_OPTIONS.map((s) => ({ value: s, label: `$${s}` }))
const FINISH_SEGMENT_OPTIONS = FINISH_FILTER_OPTIONS.map((f) => ({ value: f, label: f }))

interface ArbitrageBookProps {
  selectedUuid: string | null
  selectedFinish?: string
  onSelect: (uuid: string, rowFinish?: string) => void
  stagedPairs: Map<PairKey, ArbitrageOpportunity>
  onToggleStage: (row: ArbitrageOpportunity) => void
}

export function ArbitrageBook({
  selectedUuid,
  selectedFinish,
  onSelect,
  stagedPairs,
  onToggleStage,
}: ArbitrageBookProps) {
  const [minSpread, setMinSpread] = useState(0)
  const [finishFilter, setFinishFilter] = useState<FinishFilter>('all')
  const { rows } = useArbitrage(minSpread, finishFilter)

  const maxSpreadPct = useMemo(() => {
    if (rows.length === 0) return 1
    return Math.max(1, ...rows.map((r) => r.spread_pct))
  }, [rows])

  const selectedIndex = useMemo(
    () =>
      rows.findIndex(
        (r) => r.uuid === selectedUuid && (!selectedFinish || r.finish === selectedFinish)
      ),
    [rows, selectedUuid, selectedFinish]
  )

  const stagedCount = stagedPairs.size
  const stagedRows = useMemo(() => {
    const activeByKey = new Map(rows.map((r) => [pairKey(r), r]))
    return Array.from(stagedPairs.entries(), ([k, saved]) => activeByKey.get(k) ?? saved)
  }, [rows, stagedPairs])

  const { stagedBasis, stagedExpectedPayout, blendedROI } = useMemo(
    () => computeStagedTotals(stagedRows),
    [stagedRows]
  )

  useEffect(() => {
    if (!selectedUuid && rows.length > 0) {
      onSelect(rows[0].uuid, rows[0].finish)
    }
  }, [rows, selectedUuid, onSelect])

  useBookShortcuts(rows, selectedIndex, onSelect, onToggleStage)

  return (
    <section
      className="isolate relative flex h-full min-h-0 flex-col border-r border-border-strong bg-panel"
      aria-label="Market spread order book"
    >
      <PanelHeader
        title="Market Spread Book"
        icon={<Layers className="h-3.5 w-3.5 text-accent" />}
        right={<span className="tnum font-mono text-[10px] text-dim">{rows.length} PAIRS</span>}
      />

      <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface/50 px-3 py-1.5 text-[10px] uppercase">
        <div className="flex items-center gap-1.5">
          <span className="text-dim">Min Spread</span>
          <SegmentedControl
            options={SPREAD_SEGMENT_OPTIONS}
            value={minSpread}
            onChange={setMinSpread}
            buttonClassName="tnum"
          />
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-dim">Finish</span>
          <SegmentedControl
            options={FINISH_SEGMENT_OPTIONS}
            value={finishFilter}
            onChange={setFinishFilter}
          />
        </div>
      </div>

      <div className="grid grid-cols-[auto_1fr_auto_auto_auto_auto] gap-2 border-b border-border bg-surface/30 px-3 py-1 text-[10px] uppercase text-dim">
        <span className="w-7 text-center">ORD</span>
        <span>SKU / Asset</span>
        <span className="w-14 text-right">ASK (TCG)</span>
        <span className="w-14 text-right">BID (CK)</span>
        <span className="w-12 text-right">SPR%</span>
        <span className="w-4 text-center">★</span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {rows.length === 0 && (
          <div className="p-4 text-center text-[11px] leading-relaxed text-dim">
            No cross-vendor spreads matching &gt;= ${minSpread.toFixed(2)}. Adjust the spread
            hurdle or finish filter.
          </div>
        )}
        {rows.map((r) => {
          const key = pairKey(r)
          const selected =
            r.uuid === selectedUuid && (!selectedFinish || r.finish === selectedFinish)
          return (
            <ArbitrageRow
              key={key}
              row={r}
              selected={selected}
              isStaged={stagedPairs.has(key)}
              maxSpreadPct={maxSpreadPct}
              onSelect={onSelect}
              onToggleStage={onToggleStage}
            />
          )
        })}
      </div>

      {stagedCount > 0 && (
        <StagedBlotterHud
          stagedCount={stagedCount}
          stagedRows={stagedRows}
          stagedBasis={stagedBasis}
          stagedExpectedPayout={stagedExpectedPayout}
          blendedROI={blendedROI}
        />
      )}

      {stagedCount === 0 && (
        <div className="flex h-7 shrink-0 items-center justify-between border-t border-border-strong bg-surface px-3 text-[9.5px] uppercase text-dim">
          <span>
            <kbd className="text-muted-foreground">J</kbd>/
            <kbd className="text-muted-foreground">K</kbd> Select ·{' '}
            <kbd className="text-muted-foreground">SPC</kbd> Arm Order
          </span>
          <span className="font-mono">Direct/SYP Active</span>
        </div>
      )}
    </section>
  )
}

function ArbitrageRow({
  row,
  selected,
  isStaged,
  maxSpreadPct,
  onSelect,
  onToggleStage,
}: {
  row: ArbitrageOpportunity
  selected: boolean
  isStaged: boolean
  maxSpreadPct: number
  onSelect: (uuid: string, rowFinish?: string) => void
  onToggleStage: (row: ArbitrageOpportunity) => void
}) {
  const rowRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (selected) {
      rowRef.current?.scrollIntoView({ block: 'nearest' })
    }
  }, [selected])

  const name = displayName(row)
  const hot = row.spread_pct >= DISPLAY_THRESHOLDS.HOT_SPREAD_PCT
  const spreadBarPct = Math.min(100, Math.max(2, (row.spread_pct / maxSpreadPct) * 100))

  return (
    <button
      ref={rowRef}
      type="button"
      onClick={() => onSelect(row.uuid, row.finish)}
      className={`relative grid w-full grid-cols-[auto_1fr_auto_auto_auto_auto] items-center gap-2 border-b border-border/40 px-3 py-1 text-left font-mono text-[11px] transition-colors ${
        selected ? 'bg-accent/15 ring-1 ring-inset ring-accent/50' : 'hover:bg-surface-2/70'
      }`}
    >
      <span
        className="pointer-events-none absolute inset-y-0 left-0 bg-up/4 border-r border-up/25 transition-all duration-200"
        style={{ width: `${spreadBarPct}%` }}
        aria-hidden
      />

      <span
        onClick={(e) => {
          e.stopPropagation()
          onToggleStage(row)
        }}
        title={isStaged ? 'Disarm Order' : 'Arm Order for Execution'}
        className={`relative z-10 flex h-3.5 w-7 items-center justify-center rounded-[2px] font-mono text-[8px] font-bold uppercase tracking-wider transition-all select-none cursor-pointer ${
          isStaged
            ? 'border border-accent bg-accent text-accent-foreground shadow-[0_0_6px_rgba(74,222,128,0.3)]'
            : 'border border-border-strong bg-surface/80 text-dim hover:border-accent/60 hover:text-accent'
        }`}
      >
        {isStaged ? 'ARM' : '+'}
      </span>

      <span className="relative truncate">
        <span className={selected ? 'font-semibold text-accent' : 'text-foreground'}>{name}</span>
        {row.set_code && <span className="ml-1 text-dim">({row.set_code})</span>}
        {row.finish === 'foil' && (
          <span className="ml-1.5 rounded bg-warn/15 px-1 py-[1px] text-[8.5px] font-bold text-warn">
            FOIL
          </span>
        )}
        {row.finish === 'etched' && (
          <span className="ml-1.5 rounded bg-accent/15 px-1 py-[1px] text-[8.5px] font-bold text-accent">
            ETCH
          </span>
        )}
      </span>
      <span className="tnum relative w-14 text-right text-muted-foreground">
        {usd(row.tcg_price, { compact: true })}
      </span>
      <span className="tnum relative w-14 text-right font-medium text-foreground">
        {usd(row.ck_price, { compact: true })}
      </span>
      <span
        className={`tnum relative w-12 text-right ${
          row.spread_pct >= 0 ? 'font-semibold text-up' : 'text-down'
        }`}
      >
        {pct(row.spread_pct)}
      </span>
      <span className="relative flex w-4 justify-center">
        {hot ? (
          <Star className="h-3 w-3 fill-warn text-warn" />
        ) : (
          <ArrowUp className="h-3 w-3 text-up opacity-70" />
        )}
      </span>
    </button>
  )
}

function useBookShortcuts(
  rows: readonly ArbitrageOpportunity[],
  selectedIndex: number,
  onSelect: (uuid: string, rowFinish?: string) => void,
  onToggleStage: (row: ArbitrageOpportunity) => void
) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (isTypingTarget(e.target) || rows.length === 0) return

      const key = e.key.toLowerCase()
      if (key === 'j' || key === 'k') {
        e.preventDefault()
        const cur = selectedIndex === -1 ? 0 : selectedIndex
        const next = key === 'j' ? Math.min(cur + 1, rows.length - 1) : Math.max(cur - 1, 0)
        onSelect(rows[next].uuid, rows[next].finish)
      }

      if (e.code === 'Space') {
        e.preventDefault()
        const currentRow = rows[selectedIndex]
        if (currentRow) {
          onToggleStage(currentRow)
        }
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [rows, selectedIndex, onSelect, onToggleStage])
}

function StagedBlotterHud({
  stagedCount,
  stagedRows,
  stagedBasis,
  stagedExpectedPayout,
  blendedROI,
}: {
  stagedCount: number
  stagedRows: readonly ArbitrageOpportunity[]
  stagedBasis: number
  stagedExpectedPayout: number
  blendedROI: number
}) {
  return (
    <div className="border-t border-accent/60 bg-surface-2 px-3 py-2 shadow-2xl">
      <div className="mb-1.5 flex items-center justify-between font-mono text-[10px]">
        <span className="flex items-center gap-1.5 font-semibold uppercase text-accent">
          <Sparkles className="h-3 w-3" />
          <span>[{stagedCount}] Staged Execution Blotter</span>
        </span>
        <span className="text-dim">
          Blended ROI:{' '}
          <span
            className={`font-bold ${
              blendedROI >= DISPLAY_THRESHOLDS.GOOD_BLENDED_ROI_PCT ? 'text-up' : 'text-warn'
            }`}
          >
            {pct(blendedROI)}
          </span>
        </span>
      </div>
      <div className="flex items-center justify-between font-mono text-[10px]">
        <div className="flex items-center gap-2 text-dim">
          <span>
            Landed Basis:{' '}
            <strong className="text-foreground">{usd(stagedBasis, { compact: true })}</strong>
          </span>
          <span>·</span>
          <span>
            Exp. Liquidation:{' '}
            <strong className="text-foreground">
              {usd(stagedExpectedPayout, { compact: true })}
            </strong>
          </span>
        </div>
        <button
          type="button"
          onClick={() => exportBlotterCsv(stagedRows)}
          className="flex items-center gap-1 rounded-sm border border-accent bg-accent/20 px-2.5 py-0.5 text-[9.5px] font-semibold text-accent transition-colors hover:bg-accent hover:text-accent-foreground"
        >
          <Download className="h-3 w-3" />
          <span>Export Blotter</span>
        </button>
      </div>
    </div>
  )
}