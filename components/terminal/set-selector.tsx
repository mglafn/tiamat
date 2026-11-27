'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Layers, Search } from 'lucide-react'
import { usePrintings } from '@/lib/hooks'
import { usd } from '@/lib/format'
import { useListNavigation } from '@/lib/use-list-navigation'
import type { CardVariant } from '@/lib/types'

interface SetSelectorProps {
  uuid: string | null
  currentSetCode?: string
  currentCollectorNumber?: string | null
  onSelectUuid: (uuid: string) => void
}

export function SetSelector({
  uuid,
  currentSetCode = '—',
  currentCollectorNumber,
  onSelectUuid,
}: SetSelectorProps) {
  const [open, setOpen] = useState(false)
  const popoverRef = useRef<HTMLDivElement>(null)
  const { printings, isLoading } = usePrintings(uuid)

  useEffect(() => {
    if (!open) return
    const handleClickOutside = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [open])

  if (!uuid || (!isLoading && printings.length <= 1)) {
    return (
      <span className="inline-flex items-center gap-1 rounded-[2px] border border-border-strong bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] font-bold text-foreground">
        <span>{currentSetCode}</span>
        {currentCollectorNumber && <span className="text-dim">#{currentCollectorNumber}</span>}
      </span>
    )
  }

  return (
    <div className="relative inline-block" ref={popoverRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex items-center gap-1.5 rounded-[2px] border px-2 py-0.5 font-mono text-[10px] font-semibold transition-all ${
          open
            ? 'border-accent bg-accent/20 text-accent shadow-[0_0_8px_rgba(74,222,128,0.2)]'
            : 'border-border-strong bg-surface-2 text-accent hover:border-accent/70 hover:bg-surface-3 hover:text-foreground'
        }`}
        title="Switch Card Printing / Set"
        aria-expanded={open}
      >
        <Layers className="h-3 w-3 text-accent" />
        <span className="font-bold">{currentSetCode}</span>
        {currentCollectorNumber && (
          <span className="text-dim font-normal">#{currentCollectorNumber}</span>
        )}
        <span className="rounded bg-surface-3 px-1 py-[1px] text-[8.5px] font-bold text-muted-foreground">
          {printings.length}
        </span>
        <ChevronDown
          className={`h-3 w-3 text-dim transition-transform duration-150 ${
            open ? 'rotate-180 text-accent' : ''
          }`}
        />
      </button>

      {open && (
        <SetSelectorMenu
          uuid={uuid}
          printings={printings}
          onSelect={(pickedUuid) => {
            onSelectUuid(pickedUuid)
            setOpen(false)
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  )
}

function SetSelectorMenu({
  uuid,
  printings,
  onSelect,
  onClose,
}: {
  uuid: string
  printings: CardVariant[]
  onSelect: (uuid: string) => void
  onClose: () => void
}) {
  const [search, setSearch] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const id = requestAnimationFrame(() => inputRef.current?.focus())
    return () => cancelAnimationFrame(id)
  }, [])

  const filteredPrintings = useMemo(() => {
    if (!search.trim()) return printings
    const q = search.toLowerCase().trim()
    return printings.filter(
      (p) =>
        p.set_code.toLowerCase().includes(q) ||
        (p.collector_number && p.collector_number.toLowerCase().includes(q))
    )
  }, [printings, search])

  const { activeIndex, setActiveIndex, onKeyDown } = useListNavigation(filteredPrintings.length, {
    onEscape: onClose,
    onSelect: (index) => {
      const selected = filteredPrintings[index]
      if (selected) onSelect(selected.uuid)
    },
  })

  return (
    <div className="absolute left-0 top-full z-50 mt-1 flex w-64 flex-col overflow-hidden rounded-sm border border-border-strong bg-surface shadow-2xl animate-in fade-in zoom-in-95 duration-100">
      <div className="border-b border-border-strong bg-surface-2 p-1.5">
        <div className="flex items-center gap-1.5 rounded-[2px] border border-border bg-panel px-2 py-1">
          <Search className="h-3 w-3 text-dim" />
          <input
            ref={inputRef}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Filter set (e.g. 7ED, 2ED)…"
            className="w-full bg-transparent font-mono text-[10px] text-foreground outline-none placeholder:text-dim"
          />
          <span className="text-[8.5px] text-dim uppercase tracking-wider font-mono">
            {filteredPrintings.length} Sets
          </span>
        </div>
      </div>

      <div className="max-h-56 min-h-[40px] overflow-y-auto divide-y divide-border/30">
        {filteredPrintings.length === 0 ? (
          <div className="p-3 text-center font-mono text-[10px] text-dim">
            No matching set printings found.
          </div>
        ) : (
          filteredPrintings.map((p, idx) => {
            const isSelected = p.uuid === uuid
            const isItemActive = idx === activeIndex
            const hasFloor = p.floor_price != null && p.floor_price > 0

            return (
              <button
                key={`${p.uuid}-${p.set_code}-${idx}`}
                type="button"
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => onSelect(p.uuid)}
                className={`flex w-full items-center justify-between px-2.5 py-1.5 text-left font-mono text-[11px] transition-colors ${
                  isSelected
                    ? 'border-l-2 border-accent bg-accent/15 text-accent font-semibold'
                    : isItemActive
                      ? 'bg-surface-2 text-foreground'
                      : 'text-muted-foreground hover:bg-surface-2/60 hover:text-foreground'
                }`}
              >
                <div className="flex items-center gap-2 truncate">
                  {isSelected ? (
                    <Check className="h-3 w-3 text-accent shrink-0" />
                  ) : (
                    <span className="w-3 shrink-0" />
                  )}
                  <span className="font-bold text-foreground">{p.set_code}</span>
                  <span className="text-[10px] text-dim font-normal">
                    {p.collector_number ? `#${p.collector_number}` : '—'}
                  </span>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {hasFloor ? (
                    <span className="tnum text-[11px] font-medium text-foreground">
                      {usd(p.floor_price, { compact: true })}
                    </span>
                  ) : (
                    <span className="rounded-sm border border-border/40 bg-panel px-1 py-[1px] text-[8px] font-bold text-dim uppercase">
                      UNQUOTED
                    </span>
                  )}
                </div>
              </button>
            )
          })
        )}
      </div>

      <div className="flex items-center justify-between border-t border-border bg-panel px-2 py-1 text-[9px] uppercase tracking-wider text-dim font-mono">
        <span>↑↓ Navigate</span>
        <span>↵ Select</span>
        <span>ESC Close</span>
      </div>
    </div>
  )
}