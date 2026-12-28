'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { Loader2, RefreshCw, RotateCcw, Sparkles } from 'lucide-react'
import { apiErrorMessage, errorKind, SIGNAL_LIST_LIMIT } from '@/lib/api-client'
import { displayName, isActiveSignal, pairKey, pct, usd } from '@/lib/format'
import { useModelInfo, useSignals } from '@/lib/hooks'
import {
  FINISH_FILTER_OPTIONS,
  type Finish,
  type FinishFilter,
  type SignalItem,
  type SignalSort,
} from '@/lib/types'
import { PanelHeader, SegmentedControl } from './primitives'

const FINISH_SEGMENT_OPTIONS = FINISH_FILTER_OPTIONS.map((f) => ({ value: f, label: f }))
const MIN_PRICE_OPTIONS = [1, 5, 10, 25] as const
const MIN_PRICE_SEGMENT_OPTIONS = MIN_PRICE_OPTIONS.map((p) => ({ value: p, label: `$${p}+` }))
const SIGNAL_SORT_OPTIONS: readonly { value: SignalSort; label: string }[] = [
  { value: 'spike_prob', label: 'PROB' },
  { value: 'current_price', label: 'PRICE' },
]

function isTypingTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el) return false
  return (
    el.tagName === 'INPUT' ||
    el.tagName === 'TEXTAREA' ||
    el.tagName === 'SELECT' ||
    Boolean(el.isContentEditable)
  )
}

interface SignalListProps {
  selectedUuid: string | null
  selectedFinish?: Finish
  shortcutsEnabled?: boolean
  onSelect: (uuid: string, finish?: Finish) => void
}

export function SignalList({
  selectedUuid,
  selectedFinish,
  shortcutsEnabled = true,
  onSelect,
}: SignalListProps) {
  const [finishFilter, setFinishFilter] = useState<FinishFilter>('all')
  const [signalSort, setSignalSort] = useState<SignalSort>('spike_prob')
  const [minPrice, setMinPrice] = useState<number>(1)

  const { data: modelInfo } = useModelInfo()
  const {
    rows,
    isLoading,
    isValidating,
    error,
    mutate: retry,
  } = useSignals(finishFilter, signalSort, minPrice)

  const spikeProbThreshold = modelInfo?.spike_prob_threshold
  const spikeReturnPct = modelInfo?.spike_return_pct

  const exactIndex = useMemo(
    () =>
      rows.findIndex(
        (r) => r.uuid === selectedUuid && (!selectedFinish || r.finish === selectedFinish),
      ),
    [rows, selectedUuid, selectedFinish],
  )
  const fallbackIndex = useMemo(
    () =>
      exactIndex !== -1 || !selectedUuid ? -1 : rows.findIndex((r) => r.uuid === selectedUuid),
    [rows, selectedUuid, exactIndex],
  )
  const selectedIndex = exactIndex !== -1 ? exactIndex : fallbackIndex

  useEffect(() => {
    if (!selectedUuid && rows.length > 0) {
      onSelect(rows[0].uuid, rows[0].finish)
    }
  }, [rows, selectedUuid, onSelect])

  useEffect(() => {
    if (!shortcutsEnabled) return
    const handler = (e: KeyboardEvent) => {
      if (e.isComposing || isTypingTarget(e.target) || rows.length === 0) return
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const key = e.key.toLowerCase()
      if (key !== 'j' && key !== 'k') return
      e.preventDefault()
      const next =
        selectedIndex === -1
          ? 0
          : key === 'j'
            ? Math.min(selectedIndex + 1, rows.length - 1)
            : Math.max(selectedIndex - 1, 0)
      onSelect(rows[next].uuid, rows[next].finish)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [rows, selectedIndex, onSelect, shortcutsEnabled])

  const probTitle =
    spikeReturnPct != null
      ? `Estimated probability of >= +${Number(spikeReturnPct.toFixed(1))}% 7D move`
      : 'Estimated 7D spike probability'

  const errorHeading =
    errorKind(error) === 'timeout'
      ? 'Request Timeout'
      : errorKind(error) === 'server'
        ? 'Watchlist Unavailable'
        : 'API Backend Unreachable'

  return (
    <section
      className="flex h-full min-h-0 flex-col border-r border-border-strong bg-panel"
      aria-label="7-day spike watchlist"
    >
      <PanelHeader
        title="7D Spike Watchlist"
        icon={<Sparkles className="h-3.5 w-3.5 text-accent" />}
        right={
          <div className="flex items-center gap-2">
            <span className="tabular-nums font-mono text-[10px] text-dim">
              {rows.length >= SIGNAL_LIST_LIMIT ? `TOP ${SIGNAL_LIST_LIMIT}` : `${rows.length}`}
            </span>
            <button
              type="button"
              onClick={() => void retry()}
              title="Refresh watchlist"
              aria-label="Refresh watchlist"
              className="text-dim transition-colors hover:text-foreground"
            >
              <RefreshCw className={`h-3 w-3 ${isValidating ? 'animate-spin text-accent' : ''}`} />
            </button>
          </div>
        }
      />

      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface/50 px-3 py-1.5 text-[10px] uppercase">
        <div className="flex items-center gap-1.5">
          <span className="text-dim">Finish</span>
          <SegmentedControl
            options={FINISH_SEGMENT_OPTIONS}
            value={finishFilter}
            onChange={setFinishFilter}
          />
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-dim">Min</span>
          <SegmentedControl
            options={MIN_PRICE_SEGMENT_OPTIONS}
            value={minPrice}
            onChange={setMinPrice}
            buttonClassName="tabular-nums"
          />
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-dim">Sort</span>
          <SegmentedControl
            options={SIGNAL_SORT_OPTIONS}
            value={signalSort}
            onChange={setSignalSort}
          />
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)_4.2rem_4.2rem] gap-2 border-b border-border bg-surface/30 px-3 py-1 text-[10px] uppercase text-dim">
        <span>Card</span>
        <span className="text-right">Price</span>
        <span className="text-right" title={probTitle}>
          Spike Prob
        </span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {error && rows.length > 0 && (
          <div
            role="status"
            className="sticky top-0 z-10 border-b border-warn/30 bg-warn/10 px-3 py-1.5 font-mono text-[10px] text-warn"
          >
            Refresh failed — showing the last loaded watchlist.
          </div>
        )}
        {rows.length === 0 && isLoading && (
          <div className="flex items-center justify-center gap-2 p-4 text-[11px] text-dim">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
            <span>Loading watchlist…</span>
          </div>
        )}
        {rows.length === 0 && !isLoading && error && (
          <div className="m-3 rounded-sm border border-warn/30 bg-warn/5 p-3 text-center font-mono">
            <p className="text-[10px] font-semibold uppercase text-warn">{errorHeading}</p>
            <p className="mt-1 text-[10px] leading-relaxed text-dim">
              {apiErrorMessage(
                error,
                'Verify the API backend is running and pipeline has completed.',
              )}
            </p>
            <button
              type="button"
              onClick={() => void retry()}
              className="mt-2 inline-flex items-center gap-1 rounded-sm border border-border-strong bg-surface-2 px-2 py-0.5 text-[9.5px] font-semibold text-foreground transition-colors hover:border-accent hover:text-accent"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Retry</span>
            </button>
          </div>
        )}
        {rows.length === 0 && !isLoading && !error && (
          <div className="p-4 text-center text-[11px] text-dim">No cards match this filter.</div>
        )}

        {rows.map((r) => (
          <SignalRow
            key={pairKey(r)}
            row={r}
            spikeProbThreshold={spikeProbThreshold}
            selected={r.uuid === selectedUuid && (!selectedFinish || r.finish === selectedFinish)}
            onSelect={onSelect}
          />
        ))}
      </div>
    </section>
  )
}

function FinishBadge({ finish }: { finish: Finish }) {
  if (finish === 'foil') {
    return (
      <span className="shrink-0 rounded bg-warn/15 px-1 py-px text-[8.5px] font-bold text-warn">
        FOIL
      </span>
    )
  }
  if (finish === 'etched') {
    return (
      <span className="shrink-0 rounded bg-accent/15 px-1 py-px text-[8.5px] font-bold text-accent">
        ETCH
      </span>
    )
  }
  return null
}

function SignalRow({
  row,
  spikeProbThreshold,
  selected,
  onSelect,
}: {
  row: SignalItem
  spikeProbThreshold?: number
  selected: boolean
  onSelect: (uuid: string, finish?: Finish) => void
}) {
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest' })
  }, [selected])

  const probPct = row.spike_prob * 100
  const aboveTau =
    spikeProbThreshold != null &&
    isActiveSignal({ spike_prob: row.spike_prob, spike_prob_threshold: spikeProbThreshold })
  const label = displayName(row)
  const rowTooltip = `${label} (${row.set_code}, ${row.finish}) · ${usd(row.current_price)} · Spike prob ${pct(probPct, false)} · As of ${row.price_date}`

  return (
    <button
      ref={ref}
      type="button"
      aria-pressed={selected}
      onClick={() => onSelect(row.uuid, row.finish)}
      title={rowTooltip}
      className={`grid w-full grid-cols-[minmax(0,1fr)_4.2rem_4.2rem] items-center gap-2 border-b border-border/40 px-3 py-1.5 text-left font-mono text-[11px] transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent/70 ${
        selected ? 'bg-accent/15 ring-1 ring-inset ring-accent/50' : 'hover:bg-surface-2/70'
      }`}
    >
      <span className="flex min-w-0 items-center gap-1.5">
        <span
          title={label}
          className={`truncate ${selected ? 'font-semibold text-accent' : 'text-foreground'}`}
        >
          {label}
        </span>
        {row.set_code && <span className="shrink-0 text-[9.5px] text-dim">{row.set_code}</span>}
        <FinishBadge finish={row.finish} />
      </span>
      <span className="tabular-nums text-right text-muted-foreground">
        {usd(row.current_price, { compact: true })}
      </span>
      <span
        className={`tabular-nums text-right ${aboveTau ? 'font-semibold text-accent' : 'text-muted-foreground'}`}
      >
        {pct(probPct, false)}
      </span>
    </button>
  )
}
