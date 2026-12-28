'use client'

import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { CornerDownLeft, Loader2, Search } from 'lucide-react'
import { apiErrorMessage } from '@/lib/api-client'
import { pairKey, usd } from '@/lib/format'
import { useSearch } from '@/lib/hooks'
import type { Finish } from '@/lib/types'

interface CommandPaletteProps {
  open: boolean
  onClose: () => void
  onSelect: (uuid: string, finish?: Finish) => void
}

export function CommandPalette({ open, onClose, onSelect }: CommandPaletteProps) {
  if (!open) return null
  return <CommandPaletteDialog onClose={onClose} onSelect={onSelect} />
}

function CommandPaletteDialog({
  onClose,
  onSelect,
}: {
  onClose: () => void
  onSelect: (uuid: string, finish?: Finish) => void
}) {
  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [rawActiveIndex, setActiveIndex] = useState(0)
  const dialogRef = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (!dialog.open) {
      dialog.showModal()
      inputRef.current?.focus()
    }
    return () => {
      if (dialog.open) dialog.close()
    }
  }, [])

  useEffect(() => {
    const handler = setTimeout(() => setDebouncedQuery(query), 250)
    return () => clearTimeout(handler)
  }, [query])

  const { data: results = [], error, isLoading } = useSearch(debouncedQuery)
  const isDebouncing = query.trim() !== debouncedQuery.trim()
  const isSearching = (isLoading || isDebouncing) && query.trim().length >= 2
  const totalItems = isSearching || error ? 0 : results.length
  const footerCount = query.trim().length < 2 ? 0 : isSearching ? null : error ? 0 : totalItems

  const maxIndex = Math.max(0, totalItems - 1)
  const active = totalItems > 0 ? Math.min(rawActiveIndex, maxIndex) : 0

  useEffect(() => {
    itemRefs.current[active]?.scrollIntoView({ block: 'nearest' })
  }, [active, totalItems])

  const handleKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((prev) => Math.min(Math.min(prev, maxIndex) + 1, maxIndex))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((prev) => Math.max(Math.min(prev, maxIndex) - 1, 0))
    } else if (e.key === 'Enter' && totalItems > 0) {
      e.preventDefault()
      const pick = results[active]
      if (pick) {
        onSelect(pick.uuid, pick.finish)
        onClose()
      }
    }
  }

  return (
    <dialog
      ref={dialogRef}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
      aria-label="Card search"
      className="mx-auto mt-[12vh] w-full max-w-xl overflow-hidden rounded-md border border-border-strong bg-surface p-0 text-foreground shadow-2xl backdrop:bg-background/70 backdrop:backdrop-blur-sm"
    >
      <div className="flex items-center gap-2 border-b border-border-strong px-3">
        {isSearching ? (
          <Loader2 className="h-4 w-4 animate-spin text-accent" />
        ) : (
          <Search className="h-4 w-4 text-dim" />
        )}
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
            setActiveIndex(0)
          }}
          onKeyDown={handleKey}
          placeholder="Search scored cards ($1+)… e.g. Ragavan, Mox…"
          className="w-full bg-transparent py-3 text-[13px] text-foreground outline-none placeholder:text-dim"
          aria-label="Card name search query"
          role="combobox"
          aria-expanded={totalItems > 0}
          aria-controls="command-palette-results"
          aria-activedescendant={
            totalItems > 0 && results[active] ? `search-opt-${pairKey(results[active])}` : undefined
          }
        />
        <kbd className="rounded-sm border border-border bg-panel px-1 py-0.5 text-[10px] text-dim">
          ESC
        </kbd>
      </div>

      <div id="command-palette-results" role="listbox" className="max-h-[52vh] overflow-y-auto">
        {query.trim().length < 2 && (
          <p className="px-3 py-4 text-[11px] text-dim">
            Type at least 2 characters to search scored cards.
          </p>
        )}

        {isSearching && (
          <div className="flex items-center justify-center gap-2 p-6 text-[12px] text-dim">
            <Loader2 className="h-4 w-4 animate-spin text-accent" /> Searching watchlist…
          </div>
        )}

        {!isSearching && query.trim().length >= 2 && error && (
          <p className="px-3 py-4 text-[11px] text-warn">
            {apiErrorMessage(
              error,
              'Unable to search catalog — verify the API backend is running.',
            )}
          </p>
        )}

        {!isSearching && query.trim().length >= 2 && !error && results.length === 0 && (
          <p className="px-3 py-4 text-[11px] text-dim">
            No scored printings found for &quot;{query.trim()}&quot;.
          </p>
        )}

        {!isSearching &&
          query.trim().length >= 2 &&
          !error &&
          results.map((r, i) => {
            const isItemActive = i === active
            return (
              <button
                id={`search-opt-${pairKey(r)}`}
                key={pairKey(r)}
                role="option"
                aria-selected={isItemActive}
                ref={(el) => {
                  itemRefs.current[i] = el
                }}
                type="button"
                onMouseEnter={() => setActiveIndex(i)}
                onClick={() => {
                  onSelect(r.uuid, r.finish)
                  onClose()
                }}
                className={`flex w-full items-center gap-3 border-b border-border/40 px-3 py-2 text-left text-[12px] transition-colors ${
                  isItemActive ? 'bg-accent/15' : 'hover:bg-surface-2/60'
                }`}
              >
                <div className="min-w-0 flex-1 truncate">
                  <span className={isItemActive ? 'font-medium text-accent' : 'text-foreground'}>
                    {r.name}
                  </span>
                  <span className="ml-2 text-dim">({r.set_code})</span>
                  {r.collector_number && (
                    <span className="ml-1 font-mono text-[10px] text-dim">
                      #{r.collector_number}
                    </span>
                  )}
                  <span className="ml-2 capitalize text-dim">{r.finish}</span>
                </div>
                <span className="tabular-nums shrink-0 text-muted-foreground">
                  {usd(r.current_price, { compact: true })}
                </span>
                {isItemActive && <CornerDownLeft className="h-3.5 w-3.5 shrink-0 text-accent" />}
              </button>
            )
          })}
      </div>

      <div className="flex items-center gap-3 border-t border-border-strong bg-panel px-3 py-1.5 text-[10px] uppercase text-dim">
        <span>↑↓ Navigate</span>
        <span>↵ Load card</span>
        <span className="ml-auto">
          {footerCount == null
            ? 'Searching…'
            : `${footerCount} result${footerCount === 1 ? '' : 's'}`}
        </span>
      </div>
    </dialog>
  )
}
