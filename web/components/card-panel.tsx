'use client'

import Link from 'next/link'
import { apiErrorMessage, errorKind } from '@/lib/api-client'
import { FEATURE_LABELS, FEATURE_TOOLTIPS, formatFeatureValue, formatRarity } from '@/lib/features'
import { pct, shortUuid, usd } from '@/lib/format'
import { useForecast, useHistory, useModelInfo, useSummary } from '@/lib/hooks'
import { FINISHES, type Finish, type PriceHistoryPoint } from '@/lib/types'
import { PriceChart } from './price-chart'
import { SegmentedControl } from './primitives'

interface CardPanelProps {
  uuid: string | null
  selectedFinish: Finish
  onFinishChange: (finish: Finish) => void
}

const FINISH_SEGMENT_OPTIONS = FINISHES.map((f) => ({ value: f, label: f }))
const EMPTY_HISTORY: PriceHistoryPoint[] = []

export function CardPanel({ uuid, selectedFinish, onFinishChange }: CardPanelProps) {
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
  const targetPct = modelInfo ? Number(modelInfo.spike_return_pct.toFixed(1)) : 12

  // Backend sends feature_importances sorted descending.
  const featureKeys = forecast
    ? modelInfo && Object.keys(modelInfo.feature_importances).length > 0
      ? Object.keys(modelInfo.feature_importances).filter((k) => k in forecast.features)
      : Object.keys(forecast.features)
    : []

  return (
    <section
      className="flex h-full min-h-0 flex-col overflow-y-auto bg-surface"
      aria-label="Selected card price history and model inputs"
    >
      <div className="shrink-0 border-b border-border-strong bg-surface px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
            <h1 className="truncate text-base font-semibold text-foreground">{cardName}</h1>
            {uuid && (
              <span className="text-sm text-muted-foreground">
                · {setCode}
                {collectorNumber ? ` #${collectorNumber}` : ''}
                {forecast ? ` · ${formatRarity(forecast.rarity)}` : ''}
              </span>
            )}
            {forecast?.is_stale && (
              <span className="rounded-sm border border-warn/40 bg-warn/10 px-2 py-0.5 text-xs font-medium text-warn">
                Stale ({forecast.asof_date})
              </span>
            )}
          </div>

          <SegmentedControl
            options={FINISH_SEGMENT_OPTIONS}
            value={selectedFinish}
            onChange={onFinishChange}
            inactiveTone="dim"
            buttonClassName="capitalize font-semibold"
          />
        </div>

        <div className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
          {!uuid ? (
            <p className="text-dim">Select a card to inspect its price history and spike score.</p>
          ) : forecastLoading && !forecast ? (
            <p className="text-dim">Loading score…</p>
          ) : !forecast ? (
            <>
              {latestPoint && (
                <span className="tabular-nums text-lg font-bold text-foreground">
                  {usd(latestPoint.price)}
                </span>
              )}
              <p className="text-warn">
                {forecastError && errorKind(forecastError) !== 'not-found'
                  ? apiErrorMessage(forecastError, 'Score service unavailable.')
                  : 'No score for this finish (online-only and sub-$1.00 cards are excluded).'}
              </p>
            </>
          ) : (
            <>
              <span className="tabular-nums text-xl font-bold text-foreground">
                {usd(forecast.current_price)}
              </span>
              <span className="text-foreground">
                <strong className="tabular-nums font-semibold text-accent">
                  {pct(forecast.spike_prob * 100, false)}
                </strong>{' '}
                est. chance of +{targetPct}% in 7 days
                {modelInfo && (
                  <span className="text-muted-foreground">
                    {' '}
                    (avg {modelInfo.spike_base_rate_pct.toFixed(1)}%)
                  </span>
                )}
              </span>
            </>
          )}
        </div>
      </div>

      <div className="relative flex min-h-65 flex-1 flex-col overflow-hidden bg-panel/60">
        <div className="flex h-8 shrink-0 items-center justify-end gap-4 border-b border-border/40 px-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3.5 bg-foreground" />
            Price
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3.5" style={{ background: 'var(--sma7)' }} />
            SMA-7
          </span>
        </div>
        <PriceChart
          key={`${uuid ?? 'none'}-${selectedFinish}`}
          history={history}
          hasSelection={uuid != null}
          isLoading={historyLoading}
          hasError={Boolean(historyError)}
        />
      </div>

      <div className="shrink-0 space-y-3 border-t border-border-strong bg-panel px-4 py-3">
        {forecast && featureKeys.length > 0 && (
          <div>
            <div className="mb-2 flex items-center justify-between text-xs uppercase tracking-wider text-dim">
              <span>Model inputs</span>
              <span>{modelInfo ? 'by importance' : 'snapshot'}</span>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
              {featureKeys.map((key) => (
                <div
                  key={key}
                  title={FEATURE_TOOLTIPS[key] ?? key}
                  className="rounded-sm border border-border/60 bg-surface/50 px-2.5 py-1.5"
                >
                  <div className="truncate text-xs text-dim">{FEATURE_LABELS[key] ?? key}</div>
                  <div className="mt-0.5 tabular-nums text-sm font-semibold text-foreground">
                    {formatFeatureValue(key, forecast.features[key] ?? null, forecast.rarity)}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        <p className="text-xs text-muted-foreground">
          Ranking only, not advice.{' '}
          <Link href="/model" className="text-accent hover:underline">
            Fees erased gains in testing →
          </Link>
        </p>
      </div>
    </section>
  )
}
