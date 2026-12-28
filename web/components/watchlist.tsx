'use client'

import { useCallback, useState } from 'react'
import type { Finish } from '@/lib/types'
import { CardPanel } from './card-panel'
import { SignalList } from './signal-list'

interface CardSelection {
  uuid: string | null
  finish: Finish
}

export function Watchlist() {
  const [selection, setSelection] = useState<CardSelection>({ uuid: null, finish: 'normal' })

  const handleSelect = useCallback((uuid: string, rowFinish: Finish = 'normal') => {
    setSelection({ uuid, finish: rowFinish })
  }, [])

  const handleFinishChange = useCallback((finish: Finish) => {
    setSelection((prev) => ({ uuid: prev.uuid, finish }))
  }, [])

  return (
    <main className="grid min-h-0 flex-1 grid-cols-1 lg:h-[calc(100dvh-2.75rem)] lg:flex-none lg:grid-cols-[410px_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)] lg:overflow-hidden xl:grid-cols-[430px_minmax(0,1fr)]">
      <div className="h-[46vh] min-h-0 overflow-hidden max-lg:border-b max-lg:border-border-strong lg:h-full">
        <SignalList
          selectedUuid={selection.uuid}
          selectedFinish={selection.finish}
          onSelect={handleSelect}
        />
      </div>

      <div className="lg:h-full lg:min-h-0 lg:overflow-hidden">
        <CardPanel
          uuid={selection.uuid}
          selectedFinish={selection.finish}
          onFinishChange={handleFinishChange}
        />
      </div>
    </main>
  )
}
