'use client'

import { useEffect, useRef, useState } from 'react'
import { Loader2, RefreshCw, RotateCcw, Search, X } from 'lucide-react'
import { apiErrorMessage, errorKind, SIGNAL_LIST_LIMIT } from '@/lib/api-client'
import { displayName, pairKey, pct, usd } from '@/lib/format'
import { useSearch, useSignals } from '@/lib/hooks'
import { FINISH_FILTER_OPTIONS, type Finish, type FinishFilter } from '@/lib/types'
import { SegmentedControl } from './primitives'

const FINISH_SEGMENT_OPTIONS = FINISH_FILTER_OPTIONS.map((f) => ({ value: f, label: f }))
const MIN_PRICE_OPTIONS = [1, 5, 10, 25] as const
const MIN_PRICE_SEGMENT_OPTIONS = MIN_PRICE_OPTIONS.map((p) => ({ value: p, label: `$${p}+` }))

interface ListRowItem {
  uuid: string
  name: string
  set_code: string
  collector_number?: string | null
  finish: Finish
  current_price: number
  spike_prob: number
}

interface SignalListProps {
  selectedUuid: string | null
  selectedFinish?: Finish
  onSelect: (uuid: string, finish?: Finish) => void
}

function getErrorHeading(err: unknown, isSearchMode: boolean): string {
  const kind = errorKind(err)
  if (kind === 'timeout') return 'Request Timeout'
  if (kind === 'server') return isSearchMode ? 'Search Unavailable' : 'Watchlist Unavailable'
  return 'API Backend Unreachable'
}

export function SignalList({ selectedUuid, selectedFinish, onSelect }: SignalListProps) {
  const [finishFilter, setFinishFilter] = useState<FinishFilter>('all')
  const [minPrice, setMinPrice] = useState<number>(1)
  const [searchQuery, setSearchQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchQuery), 250)
    return () => clearTimeout(timer)
  }, [searchQuery])

  const rawTrimmed = searchQuery.trim()
  const isSearchMode = rawTrimmed.length >= 2
  const isDebouncing = isSearchMode && rawTrimmed !== debouncedQuery.trim()

  const {
    rows: watchlistRows,
    isLoading: watchlistLoading,
    isValidating: watchlistValidating,
    error: watchlistError,
    mutate: retryWatchlist,
  } = useSignals(finishFilter, minPrice)

  const {
    data: searchResults = [],
    isLoading: searchLoading,
    error: searchError,
    mutate: retrySearch,
  } = useSearch(isSearchMode ? debouncedQuery : '')

  useEffect(() => {
    if (!selectedUuid && !isSearchMode && watchlistRows.length > 0) {
      onSelect(watchlistRows[0].uuid, watchlistRows[0].finish)
    }
  }, [watchlistRows, selectedUuid, isSearchMode, onSelect])

  const activeRows: ListRowItem[] = isSearchMode ? searchResults : watchlistRows
  const activeLoading = isSearchMode ? isDebouncing || searchLoading : watchlistLoading
  const activeError = isSearchMode ? (isDebouncing ? null : searchError) : watchlistError
  const retry = isSearchMode ? retrySearch : retryWatchlist
  const errorHeading = getErrorHeading(activeError, isSearchMode)
  const countLabel =
    watchlistRows.length >= SIGNAL_LIST_LIMIT
      ? `Top ${SIGNAL_LIST_LIMIT}`
      : `${watchlistRows.length}`

  return (
    <section
      className="flex h-full min-h-0 flex-col border-r border-border-strong bg-panel"
      aria-label="7-day spike watchlist"
    >
      <div className="border-b border-border bg-surface px-3 py-2.5">
        <div className="flex items-center gap-2 rounded-sm border border-border-strong bg-background px-2.5 py-1.5 focus-within:border-accent">
          {isSearchMode && activeLoading ? (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent" />
          ) : (
            <Search className="h-4 w-4 shrink-0 text-dim" />
          )}
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search cards…"
            aria-label="Search cards"
            className="w-full bg-transparent text-sm text-foreground outline-none placeholder:text-dim"
          />
          {searchQuery.length > 0 && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              aria-label="Clear search"
              className="shrink-0 text-dim transition-colors hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        {rawTrimmed.length === 1 && (
          <p className="mt-1.5 text-xs text-dim">Type at least 2 characters to search.</p>
        )}
      </div>

      {!isSearchMode ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-surface/50 px-3 py-2 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="uppercase text-dim">Finish</span>
            <SegmentedControl
              options={FINISH_SEGMENT_OPTIONS}
              value={finishFilter}
              onChange={setFinishFilter}
              buttonClassName="capitalize"
            />
          </div>
          <div className="flex items-center gap-1.5">
            <span className="uppercase text-dim">Min</span>
            <SegmentedControl
              options={MIN_PRICE_SEGMENT_OPTIONS}
              value={minPrice}
              onChange={setMinPrice}
              buttonClassName="tabular-nums"
            />
          </div>
          <div className="ml-auto flex items-center gap-2">
            <span className="tabular-nums text-xs text-dim">{countLabel}</span>
            <button
              type="button"
              onClick={() => void retryWatchlist()}
              title="Refresh watchlist"
              aria-label="Refresh watchlist"
              className="text-dim transition-colors hover:text-foreground"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${watchlistValidating ? 'animate-spin text-accent' : ''}`}
              />
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-between border-b border-border bg-surface/50 px-3 py-1.5 text-xs text-dim">
          <span>Search results</span>
          <span className="tabular-nums">
            {activeLoading
              ? 'Searching…'
              : activeError
                ? 'Unavailable'
                : `${searchResults.length} result${searchResults.length === 1 ? '' : 's'}`}
          </span>
        </div>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)_4.75rem_5.5rem] gap-2 border-b border-border bg-surface/30 px-3 py-1.5 text-xs uppercase text-dim">
        <span>Card</span>
        <span className="text-right">Price</span>
        <span className="text-right" title="Estimated chance of +12% in 7 days">
          +12% (7d)
        </span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {activeError && activeRows.length > 0 && (
          <div
            role="status"
            className="sticky top-0 z-10 border-b border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn"
          >
            Refresh failed — showing the last loaded list.
          </div>
        )}
        {(activeLoading && activeRows.length === 0) || (isSearchMode && isDebouncing) ? (
          <div className="flex items-center justify-center gap-2 p-6 text-sm text-dim">
            <Loader2 className="h-4 w-4 animate-spin text-accent" />
            <span>{isSearchMode ? 'Searching…' : 'Loading watchlist…'}</span>
          </div>
        ) : activeError && activeRows.length === 0 ? (
          <div className="m-3 rounded-sm border border-warn/30 bg-warn/5 p-4 text-center">
            <p className="text-xs font-semibold uppercase text-warn">{errorHeading}</p>
            <p className="mt-1.5 text-xs leading-relaxed text-dim">
              {apiErrorMessage(
                activeError,
                'Verify the API backend is running and pipeline has completed.',
              )}
            </p>
            <button
              type="button"
              onClick={() => void retry()}
              className="mt-3 inline-flex items-center gap-1.5 rounded-sm border border-border-strong bg-surface-2 px-3 py-1 text-xs font-semibold text-foreground transition-colors hover:border-accent hover:text-accent"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Retry</span>
            </button>
          </div>
        ) : activeRows.length === 0 ? (
          <div className="p-6 text-center text-sm text-dim">
            {isSearchMode
              ? `No scored printings found for "${rawTrimmed}".`
              : 'No cards match this filter.'}
          </div>
        ) : (
          activeRows.map((r) => (
            <SignalRow
              key={pairKey(r)}
              row={r}
              selected={r.uuid === selectedUuid && (!selectedFinish || r.finish === selectedFinish)}
              onSelect={onSelect}
            />
          ))
        )}
      </div>
    </section>
  )
}

function FinishBadge({ finish }: { finish: Finish }) {
  if (finish === 'foil') {
    return (
      <span className="shrink-0 rounded bg-warn/15 px-1.5 py-0.5 text-xs font-semibold text-warn">
        FOIL
      </span>
    )
  }
  if (finish === 'etched') {
    return (
      <span className="shrink-0 rounded bg-accent/15 px-1.5 py-0.5 text-xs font-semibold text-accent">
        ETCH
      </span>
    )
  }
  return null
}

function SignalRow({
  row,
  selected,
  onSelect,
}: {
  row: ListRowItem
  selected: boolean
  onSelect: (uuid: string, finish?: Finish) => void
}) {
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest' })
  }, [selected])

  const probPct = row.spike_prob * 100
  const label = displayName(row)
  const setLabel = row.collector_number ? `${row.set_code} #${row.collector_number}` : row.set_code

  return (
    <button
      ref={ref}
      type="button"
      aria-pressed={selected}
      onClick={() => onSelect(row.uuid, row.finish)}
      title={`${label} (${setLabel}, ${row.finish})`}
      className={`grid w-full grid-cols-[minmax(0,1fr)_4.75rem_5.5rem] items-center gap-2 border-b border-border/40 px-3 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent/70 ${
        selected ? 'bg-accent/15 ring-1 ring-inset ring-accent/50' : 'hover:bg-surface-2/70'
      }`}
    >
      <span className="flex min-w-0 items-center gap-1.5">
        <span className={`truncate ${selected ? 'font-semibold text-accent' : 'text-foreground'}`}>
          {label}
        </span>
        {row.set_code && <span className="shrink-0 text-xs text-dim">{row.set_code}</span>}
        <FinishBadge finish={row.finish} />
      </span>
      <span className="tabular-nums text-right text-muted-foreground">
        {usd(row.current_price, { compact: true })}
      </span>
      <span className="tabular-nums text-right font-medium text-foreground">
        {pct(probPct, false)}
      </span>
    </button>
  )
}
