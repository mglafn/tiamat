'use client'

import { useState } from 'react'
import { BarChart3 } from 'lucide-react'
import type { Finish } from '@/lib/types'
import { CardTab } from './card-tab'
import { EvalTab } from './eval-tab'
import { PanelHeader } from './primitives'

export function DetailsPanel({
  uuid,
  selectedFinish,
}: {
  uuid: string | null
  selectedFinish: Finish
}) {
  const [tab, setTab] = useState<'card' | 'eval'>('card')

  return (
    <section
      className="flex h-full min-h-0 flex-col border-l border-border-strong bg-panel font-mono"
      aria-label="Card details and model evaluation"
    >
      <PanelHeader
        title="Details & Eval"
        icon={<BarChart3 className="h-3.5 w-3.5 text-accent" />}
      />

      <div role="tablist" className="flex border-b border-border text-[10px] uppercase">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'card'}
          onClick={() => setTab('card')}
          className={`flex-1 py-1.5 font-semibold transition-colors ${
            tab === 'card'
              ? 'border-b-2 border-accent bg-surface text-accent'
              : 'text-dim hover:text-foreground'
          }`}
        >
          Card Inputs
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'eval'}
          onClick={() => setTab('eval')}
          className={`flex-1 py-1.5 font-semibold transition-colors ${
            tab === 'eval'
              ? 'border-b-2 border-accent bg-surface text-accent'
              : 'text-dim hover:text-foreground'
          }`}
        >
          Model Eval
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === 'card' ? <CardTab uuid={uuid} selectedFinish={selectedFinish} /> : <EvalTab />}
      </div>
    </section>
  )
}
