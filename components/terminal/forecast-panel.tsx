'use client'

import { useMemo, useState } from 'react'
import { ShieldAlert, TrendingUp } from 'lucide-react'
import { buildChartGeometry } from '@/lib/chart-geometry'
import { FINISHES } from '@/lib/finishes'
import { pct, shortUuid, usd } from '@/lib/format'
import { useForecast, useHistory, useSummary } from '@/lib/hooks'
import { buildTimeSeries } from '@/lib/series'
import type { PredictionResponse } from '@/lib/types'
import { ForecastChart } from './forecast-chart'
import { SegmentedControl } from './primitives'
import { SetSelector } from './set-selector'

interface ForecastPanelProps {
  uuid: string | null
  selectedFinish?: string
  onFinishChange?: (finish: string) => void
  onSelectUuid?: (uuid: string) => void
}

const FINISH_SEGMENT_OPTIONS = FINISHES.map((f) => ({ value: f, label: f }))
const NOOP = () => {}

export function ForecastPanel({
  uuid,
  selectedFinish = 'normal',
  onFinishChange = NOOP,
  onSelectUuid = NOOP,
}: ForecastPanelProps) {
  const [showBands, setShowBands] = useState(true)

  const { data: history = [] } = useHistory(uuid, selectedFinish, 60)
  const { data: forecast = null } = useForecast(uuid, selectedFinish)
  const { data: summary = null } = useSummary(uuid)

  const { points, stats } = useMemo(
    () => buildTimeSeries(history ?? [], forecast ?? null),
    [history, forecast]
  )
  const geometry = useMemo(() => buildChartGeometry(points), [points])

  const cardName = summary?.name ?? (uuid ? shortUuid(uuid) : 'No Asset Selected')
  const setCode = summary?.set_code ?? '—'
  const collectorNumber = summary?.collector_number ?? null

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface font-mono">
      <div className="flex flex-wrap items-center justify-between border-b border-border-strong bg-surface-2 px-3 py-1.5 text-[10px]">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-3.5 w-3.5 text-accent" />
          <span className="font-bold uppercase tracking-wider text-foreground">Asset Forecast</span>
          <span className="text-border-strong">|</span>
          <span className="font-semibold text-accent">{cardName}</span>
          <SetSelector
            uuid={uuid}
            currentSetCode={setCode}
            currentCollectorNumber={collectorNumber}
            onSelectUuid={onSelectUuid}
          />
          {uuid && <span className="text-[9px] text-dim">UUID {shortUuid(uuid)}</span>}
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden items-center gap-2 text-dim sm:flex">
            <span>
              Realized Vol:{' '}
              <strong className="font-semibold text-foreground">
                {stats.realizedVol.toFixed(1)}%
              </strong>
            </span>
            <span>·</span>
            <span>
              Drift:{' '}
              <strong
                className={`font-semibold ${stats.meanOverSigma >= 0 ? 'text-up' : 'text-down'}`}
              >
                {stats.meanOverSigma >= 0 ? '+' : ''}
                {stats.meanOverSigma.toFixed(2)}
              </strong>
            </span>
            <span>·</span>
            <span>
              Last Close:{' '}
              <strong className="font-semibold text-foreground">{usd(stats.lastClose)}</strong>
            </span>
          </div>

          <div className="flex items-center gap-1 rounded-sm border border-border bg-surface px-1 py-0.5">
            <button
              type="button"
              onClick={() => setShowBands((b) => !b)}
              className={`rounded-[2px] px-1.5 py-[1px] text-[9px] font-semibold transition-colors ${
                showBands
                  ? 'bg-surface-3 text-foreground'
                  : 'text-dim opacity-50 hover:text-foreground'
              }`}
            >
              ±MAE cone
            </button>
          </div>

          <SegmentedControl
            options={FINISH_SEGMENT_OPTIONS}
            value={selectedFinish}
            onChange={onFinishChange}
            inactiveTone="dim"
            className="overflow-visible"
            buttonClassName="text-[9px] font-bold uppercase"
            activeClassName="font-bold"
          />
        </div>
      </div>

      <div className="relative min-h-0 flex-1 overflow-hidden bg-panel/60">
        <ForecastChart geometry={geometry} hasPoints={points.length > 0} showBands={showBands} />
      </div>

      <ForecastStatBar forecast={forecast} />
    </div>
  )
}

function ForecastStatBar({ forecast }: { forecast: PredictionResponse | null }) {
  return (
    <div className="flex h-8 items-center justify-between border-t border-border-strong bg-surface-2 px-3 text-[10px]">
      <div className="flex items-center gap-4">
        <span className="flex items-center gap-1.5 text-dim">
          <span className="h-1.5 w-1.5 rounded-full bg-accent" />
          7D Projected Exit:{' '}
          <strong className="font-semibold text-foreground">
            {forecast?.predicted_7d_price ? usd(forecast.predicted_7d_price) : '—'}
          </strong>
          <span
            className={`font-semibold ${
              (forecast?.predicted_gain_pct || 0) >= 0 ? 'text-up' : 'text-down'
            }`}
          >
            ({pct(forecast?.predicted_gain_pct || 0)})
          </span>
        </span>

        <span className="text-border-strong">|</span>

        <span className="text-dim">
          Model MAE:{' '}
          <strong className="font-semibold text-muted-foreground">
            {forecast?.model_mae ? usd(forecast.model_mae) : '—'}
          </strong>
        </span>

        <span className="text-dim">
          Safety Floor:{' '}
          <strong
            className={`font-semibold ${(forecast?.cqr_lpb || 0) >= -15.0 ? 'text-up' : 'text-warn'}`}
          >
            {forecast?.cqr_lpb != null ? pct(forecast.cqr_lpb) : '—'}
          </strong>
        </span>
      </div>

      <VetoPill forecast={forecast} />
    </div>
  )
}

function VetoPill({ forecast }: { forecast: PredictionResponse | null }) {
  if (!forecast) {
    return (
      <span className="inline-flex items-center gap-1 rounded-[2px] border border-border bg-surface px-2 py-0.5 text-[9px] font-semibold text-dim">
        <span>NO FORECAST</span>
      </span>
    )
  }
  if (forecast.is_defensive_vetoed) {
    return (
      <span className="inline-flex items-center gap-1 rounded-[2px] border border-warn/40 bg-warn/10 px-2 py-0.5 text-[9px] font-semibold text-warn">
        <ShieldAlert className="h-3 w-3" />
        <span>TRADE BLOCKED</span>
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-[2px] border border-up/40 bg-up/10 px-2 py-0.5 text-[9px] font-semibold text-up">
      <span>ALPHA SIGNAL ACTIVE</span>
    </span>
  )
}