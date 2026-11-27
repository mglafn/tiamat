'use client'

import { useCallback, useEffect, useState } from 'react'
import { SWRConfig } from 'swr'
import { isTypingTarget } from '@/lib/dom'
import { pairKey, type ArbitrageOpportunity, type PairKey, type TerminalMode } from '@/lib/types'
import { StatusBar } from './status-bar'
import { Ticker } from './ticker'
import { ArbitrageBook } from './arbitrage-book'
import { ForecastPanel } from './forecast-panel'
import { TelemetryPanel } from './telemetry-panel'
import { QueryConsole } from './query-console'
import { CommandPalette } from './command-palette'

interface AssetSelection {
  uuid: string | null
  finish: string
}

function deriveMode(paletteOpen: boolean, stagedCount: number): TerminalMode {
  if (paletteOpen) return 'SEARCH'
  if (stagedCount > 0) return 'BATCH'
  return 'NORMAL'
}

export function Terminal() {
  const [selection, setSelection] = useState<AssetSelection>({ uuid: null, finish: 'normal' })
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [stagedPairs, setStagedPairs] = useState<Map<PairKey, ArbitrageOpportunity>>(
    () => new Map()
  )

  const currentMode = deriveMode(paletteOpen, stagedPairs.size)

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (isTypingTarget(e.target)) return

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((o) => !o)
      }
    }

    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  const handleSelect = useCallback((uuid: string, rowFinish: string = 'normal') => {
    setSelection({ uuid, finish: rowFinish })
  }, [])

  const handleSelectUuid = useCallback((uuid: string) => {
    setSelection((prev) => ({ uuid, finish: prev.finish }))
  }, [])

  const handleFinishChange = useCallback((finish: string) => {
    setSelection((prev) => ({ uuid: prev.uuid, finish }))
  }, [])

  const handleToggleStage = useCallback((row: ArbitrageOpportunity) => {
    const key = pairKey(row)
    setStagedPairs((prev) => {
      const next = new Map(prev)
      if (next.has(key)) {
        next.delete(key)
      } else {
        next.set(key, row)
      }
      return next
    })
  }, [])

  return (
    <SWRConfig value={{ revalidateOnFocus: false }}>
      <div className="grid-scan flex h-dvh flex-col overflow-hidden bg-background text-foreground">
        <StatusBar onOpenSearch={() => setPaletteOpen(true)} mode={currentMode} />

        <Ticker />

        <main className="grid min-h-0 flex-1 grid-cols-1 overflow-hidden lg:grid-cols-[340px_minmax(0,1fr)_300px] xl:grid-cols-[380px_minmax(0,1fr)_340px]">
          <div className="h-full min-h-0 overflow-hidden max-lg:h-[42vh] max-lg:border-b max-lg:border-border-strong">
            <ArbitrageBook
              selectedUuid={selection.uuid}
              selectedFinish={selection.finish}
              onSelect={handleSelect}
              stagedPairs={stagedPairs}
              onToggleStage={handleToggleStage}
            />
          </div>

          <div className="h-full min-h-0 overflow-hidden max-lg:h-[52vh]">
            <ForecastPanel
              uuid={selection.uuid}
              selectedFinish={selection.finish}
              onFinishChange={handleFinishChange}
              onSelectUuid={handleSelectUuid}
            />
          </div>

          <div className="h-full min-h-0 overflow-hidden max-lg:border-t max-lg:border-border-strong">
            <TelemetryPanel uuid={selection.uuid} selectedFinish={selection.finish} />
          </div>
        </main>

        <QueryConsole />

        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onSelect={handleSelect}
        />
      </div>
    </SWRConfig>
  )
}