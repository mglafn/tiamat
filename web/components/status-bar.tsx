'use client'

import { Search } from 'lucide-react'
import { useHealth } from '@/lib/hooks'

export function StatusBar({ onOpenSearch }: { onOpenSearch: () => void }) {
  const { data: health } = useHealth()
  const isChecking = !health
  const isOnline = health?.status === 'healthy'
  const isDegraded = health?.status === 'degraded'
  const isStale = isOnline && Boolean(health.snapshot_stale)

  const dbValue = isChecking ? 'Checking' : health.db_connected ? 'Connected' : 'Offline'
  const dbTone = isChecking ? 'text-dim' : health.db_connected ? 'text-up' : 'text-down'
  const modelValue = isChecking ? 'Checking' : health.model_loaded ? 'Ready' : 'Missing'
  const modelTone = isChecking ? 'text-dim' : health.model_loaded ? 'text-up' : 'text-warn'

  const ledClass = isChecking
    ? 'bg-dim animate-pulse motion-reduce:animate-none'
    : isOnline && !isStale
      ? 'bg-up animate-blink motion-reduce:animate-none'
      : isDegraded || isStale
        ? 'bg-warn'
        : 'bg-down'
  const ledLabel = isChecking
    ? 'System status checking'
    : isStale
      ? 'Snapshot stale'
      : isOnline
        ? 'System online'
        : isDegraded
          ? 'System degraded'
          : 'System offline'

  return (
    <header className="flex h-8 shrink-0 items-center gap-3 border-b border-border-strong bg-surface px-3 text-[10px] uppercase tracking-wide">
      <div className="flex items-center gap-1.5">
        <span className="font-bold tracking-widest text-foreground">TIAMAT</span>
        <span
          className={`h-1.5 w-1.5 rounded-full ${ledClass}`}
          role="img"
          aria-label={ledLabel}
          title={ledLabel}
        />
      </div>

      <Stat label="DuckDB" value={dbValue} tone={dbTone} />
      <Stat label="Watchlist" value={modelValue} tone={modelTone} />
      {health?.snapshot_date && (
        <Stat
          label="Snapshot"
          value={isStale ? `${health.snapshot_date} (Stale)` : health.snapshot_date}
          tone={isStale ? 'text-warn' : 'text-muted-foreground'}
        />
      )}

      <div className="ml-auto flex items-center gap-2">
        <button
          type="button"
          onClick={onOpenSearch}
          className="flex items-center gap-2 rounded-sm border border-border bg-surface-2 px-2 py-0.5 text-dim transition-colors hover:border-border-strong hover:text-foreground"
        >
          <Search className="h-3 w-3" />
          <span>Search Card</span>
          <kbd className="rounded-sm border border-border-strong bg-background px-1 text-[9px] text-muted-foreground">
            ⌘K
          </kbd>
        </button>
      </div>
    </header>
  )
}

function Stat({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <span className="hidden items-center gap-1 md:flex">
      <span className="text-dim">{label}:</span>
      <span className={tone}>{value}</span>
    </span>
  )
}
