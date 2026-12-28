'use client'

import { TrendingUp } from 'lucide-react'
import { errorKind } from '@/lib/api-client'
import { isActiveSignal, pct, shortUuid, usd } from '@/lib/format'
import { useForecast, useHistory, useModelInfo, useSummary } from '@/lib/hooks'
import { FINISHES, type Finish, type PredictionResponse, type PriceHistoryPoint } from '@/lib/types'
import { ForecastChart } from './forecast-chart'
import { SegmentedControl } from './primitives'

interface ForecastPanelProps {
  uuid: string | null
  selectedFinish: Finish
  onFinishChange: (finish: Finish) => void
}

const FINISH_SEGMENT_OPTIONS = FINISHES.map((f) => ({ value: f, label: f }))
const EMPTY_HISTORY: PriceHistoryPoint[] = []

export function ForecastPanel({ uuid, selectedFinish, onFinishChange }: ForecastPanelProps) {
  const { data: summary } = useSummary(uuid)
  const { data: modelInfo } = useModelInfo()
  const {
    data: forecast = null,
    error: forecastError,
    isLoading: forecastLoading,
  } = useForecast(uuid, selectedFinish)
  const {
    data: history = EMPTY_HISTORY,
    error: historyError,
    isLoading: historyLoading,
  } = useHistory(uuid, selectedFinish, 60)

  const latestPoint = history.length > 0 ? history[history.length - 1] : null
  const cardName = summary?.name ?? (uuid ? shortUuid(uuid) : 'No Card Selected')
  const setCode = summary?.set_code ?? '—'
  const collectorNumber = summary?.collector_number ?? null
  const thresholdLabel = modelInfo
    ? `>=+${Number(modelInfo.spike_return_pct.toFixed(1))}%`
    : 'spike'

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface font-mono">
      <div className="flex flex-wrap items-center justify-between gap-y-1 border-b border-border-strong bg-surface px-3 py-1.5 text-[10px]">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-3.5 w-3.5 text-accent" />
          <span className="font-bold uppercase tracking-wider text-foreground">Price History</span>
          <span className="text-border-strong">|</span>
          <span className="font-semibold text-accent">{cardName}</span>
          {uuid && (
            <span className="inline-flex items-center gap-1 rounded-[2px] border border-border-strong bg-surface-2 px-1.5 py-0.5 text-[10px] font-bold text-foreground">
              <span>{setCode}</span>
              {collectorNumber && <span className="text-dim">#{collectorNumber}</span>}
            </span>
          )}
          {forecast && (
            <span
              className={`rounded-[2px] border px-1.5 py-0.5 text-[9px] font-semibold uppercase ${
                forecast.is_stale
                  ? 'border-warn/40 bg-warn/10 text-warn'
                  : 'border-border bg-surface text-dim'
              }`}
            >
              {forecast.is_stale ? `STALE ${forecast.asof_date}` : `ASOF ${forecast.asof_date}`}
            </span>
          )}
        </div>

        <SegmentedControl
          options={FINISH_SEGMENT_OPTIONS}
          value={selectedFinish}
          onChange={onFinishChange}
          inactiveTone="dim"
          buttonClassName="text-[9px] font-bold uppercase"
          activeClassName="font-bold"
        />
      </div>

      <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-panel/60">
        <div className="flex h-7 shrink-0 items-center justify-end gap-3 border-b border-border/40 px-3 text-[9px] text-dim">
          <span className="flex items-center gap-1">
            <span className="inline-block h-0.5 w-3 bg-foreground" />
            Price
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block h-0.5 w-3" style={{ background: 'var(--sma7)' }} />
            SMA-7
          </span>
        </div>
        <ForecastChart
          history={history}
          hasSelection={uuid != null}
          isLoading={historyLoading}
          hasError={Boolean(historyError)}
        />
      </div>

      <div className="flex h-8 shrink-0 items-center justify-between gap-2 overflow-hidden border-t border-border-strong bg-surface-2 px-3 text-[10px]">
        <div className="flex min-w-0 items-center gap-3 overflow-hidden whitespace-nowrap tabular-nums">
          <span className="text-dim">
            Current:{' '}
            <strong className="font-semibold text-foreground">
              {forecast ? usd(forecast.current_price) : latestPoint ? usd(latestPoint.price) : '—'}
            </strong>
          </span>
          <span className="hidden text-dim sm:inline">
            SMA-7:{' '}
            <strong className="text-muted-foreground">
              {latestPoint?.sma_7 != null ? usd(latestPoint.sma_7) : '—'}
            </strong>
          </span>
          <span className="text-dim">
            P({thresholdLabel}):{' '}
            <strong
              className={
                forecast && isActiveSignal(forecast)
                  ? 'font-semibold text-accent'
                  : 'text-foreground'
              }
            >
              {forecast ? pct(forecast.spike_prob * 100, false) : '—'}
            </strong>
          </span>
        </div>

        <StatusPill
          hasSelection={uuid != null}
          forecast={forecast}
          forecastError={forecastError}
          forecastLoading={forecastLoading}
        />
      </div>
    </div>
  )
}

function StatusPill({
  hasSelection,
  forecast,
  forecastError,
  forecastLoading,
}: {
  hasSelection: boolean
  forecast: PredictionResponse | null
  forecastError: unknown
  forecastLoading: boolean
}) {
  if (!hasSelection) {
    return (
      <span className="rounded-[2px] border border-border bg-surface px-2 py-0.5 text-[9px] font-semibold text-dim">
        NO CARD
      </span>
    )
  }
  if (forecastLoading && !forecast) {
    return (
      <span className="rounded-[2px] border border-border bg-surface px-2 py-0.5 text-[9px] font-semibold text-dim">
        LOADING
      </span>
    )
  }
  if (!forecast) {
    const label =
      forecastError && errorKind(forecastError) !== 'not-found' ? 'UNAVAILABLE' : 'NO SCORE'
    return (
      <span className="rounded-[2px] border border-border bg-surface px-2 py-0.5 text-[9px] font-semibold text-dim">
        {label}
      </span>
    )
  }
  if (isActiveSignal(forecast)) {
    return (
      <span
        className="rounded-[2px] border border-accent/40 bg-accent/10 px-2 py-0.5 text-[9px] font-semibold text-accent"
        title="spike_prob >= threshold (ranking estimate, not a buy recommendation)"
      >
        ABOVE THRESHOLD
      </span>
    )
  }
  return (
    <span className="rounded-[2px] border border-border bg-surface px-2 py-0.5 text-[9px] font-semibold text-muted-foreground">
      BELOW THRESHOLD
    </span>
  )
}
