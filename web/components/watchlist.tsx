'use client'

import { useCallback, useEffect, useState } from 'react'
import { SWRConfig } from 'swr'
import { ApiError } from '@/lib/api-client'
import type { Finish } from '@/lib/types'
import { CommandPalette } from './command-palette'
import { DetailsPanel } from './details-panel'
import { ForecastPanel } from './forecast-panel'
import { SignalList } from './signal-list'
import { StatusBar } from './status-bar'

function shouldRetryOnError(err: unknown): boolean {
  return !(err instanceof ApiError && err.status >= 400 && err.status < 500)
}

interface CardSelection {
  uuid: string | null
  finish: Finish
}

export function Watchlist() {
  return (
    <SWRConfig value={{ revalidateOnFocus: false, shouldRetryOnError }}>
      <WatchlistWorkspace />
    </SWRConfig>
  )
}

function WatchlistWorkspace() {
  const [selection, setSelection] = useState<CardSelection>({ uuid: null, finish: 'normal' })
  const [paletteOpen, setPaletteOpen] = useState(false)

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((o) => !o)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  const handleSelect = useCallback((uuid: string, rowFinish: Finish = 'normal') => {
    setSelection({ uuid, finish: rowFinish })
  }, [])

  const handleFinishChange = useCallback((finish: Finish) => {
    setSelection((prev) => ({ uuid: prev.uuid, finish }))
  }, [])

  return (
    <div className="grid-scan flex h-dvh flex-col overflow-hidden bg-background text-foreground">
      <StatusBar onOpenSearch={() => setPaletteOpen(true)} />

      <main className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[360px_minmax(0,1fr)_350px] lg:overflow-hidden xl:grid-cols-[390px_minmax(0,1fr)_390px]">
        <div className="h-[42vh] min-h-0 overflow-hidden max-lg:border-b max-lg:border-border-strong lg:h-full">
          <SignalList
            selectedUuid={selection.uuid}
            selectedFinish={selection.finish}
            shortcutsEnabled={!paletteOpen}
            onSelect={handleSelect}
          />
        </div>

        <div className="h-[52vh] min-h-0 overflow-hidden lg:h-full">
          <ForecastPanel
            uuid={selection.uuid}
            selectedFinish={selection.finish}
            onFinishChange={handleFinishChange}
          />
        </div>

        <div className="h-[60vh] min-h-0 overflow-hidden max-lg:border-t max-lg:border-border-strong lg:h-full">
          <DetailsPanel uuid={selection.uuid} selectedFinish={selection.finish} />
        </div>
      </main>

      <footer className="flex h-7 shrink-0 items-center border-t border-border-strong bg-surface px-3 font-mono text-[10px] text-dim">
        <span>
          <kbd className="text-muted-foreground">J</kbd>/
          <kbd className="text-muted-foreground">K</kbd> Navigate ·{' '}
          <kbd className="text-muted-foreground">⌘K / Ctrl+K</kbd> Search Scored Cards
        </span>
      </footer>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onSelect={handleSelect}
      />
    </div>
  )
}
