'use client'

import { apiErrorMessage, errorKind } from '@/lib/api-client'
import { FEATURE_LABELS, formatFeatureValue, formatRarity } from '@/lib/features'
import { isActiveSignal, pct, shortUuid, usd } from '@/lib/format'
import { useForecast, useModelInfo, useSummary } from '@/lib/hooks'
import type { Finish } from '@/lib/types'

export function CardTab({ uuid, selectedFinish }: { uuid: string | null; selectedFinish: Finish }) {
  const { data: summary } = useSummary(uuid)
  const { data: modelInfo } = useModelInfo()
  const {
    data: forecast = null,
    error: forecastError,
    isLoading: forecastLoading,
  } = useForecast(uuid, selectedFinish)

  const cardName = summary?.name ?? (uuid ? shortUuid(uuid) : null)
  const aboveThreshold = forecast != null && isActiveSignal(forecast)
  // Backend already sends feature_importances sorted descending.
  const featureKeys = forecast
    ? modelInfo && Object.keys(modelInfo.feature_importances).length > 0
      ? Object.keys(modelInfo.feature_importances).filter((k) => k in forecast.features)
      : Object.keys(forecast.features)
    : []

  return (
    <>
      {uuid && (
        <div className="border-b border-border/60 bg-surface/40 p-3">
          <div className="text-[10px] uppercase text-dim">Selected Card</div>
          <div className="mt-0.5 text-[13px] font-semibold text-accent">{cardName}</div>
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-dim">
            <span>
              Finish <strong className="capitalize text-foreground">{selectedFinish}</strong>
            </span>
            <span>
              Set{' '}
              <strong className="text-foreground">
                {summary?.set_code ?? '—'}
                {summary?.collector_number && (
                  <span className="ml-1 font-normal text-dim">#{summary.collector_number}</span>
                )}
              </strong>
            </span>
            {forecast && (
              <span>
                Rarity <strong className="text-foreground">{formatRarity(forecast.rarity)}</strong>
              </span>
            )}
          </div>
        </div>
      )}

      <div className="border-b border-border/60 p-3">
        <div className="mb-2 text-[10px] uppercase text-dim">7D Spike Estimate</div>
        {!uuid ? (
          <p className="text-[10.5px] text-dim">Select a card to inspect its spike score.</p>
        ) : forecastLoading && !forecast ? (
          <p className="text-[10.5px] text-dim">Loading score…</p>
        ) : !forecast ? (
          <p className="text-[10.5px] text-warn">
            {forecastError && errorKind(forecastError) !== 'not-found'
              ? apiErrorMessage(forecastError, 'Score service unavailable.')
              : 'No score for this finish (online-only and sub-$1.00 cards are excluded).'}
          </p>
        ) : (
          <div className="grid grid-cols-2 gap-1.5">
            <div className="rounded-sm border border-border/60 bg-surface/50 px-2 py-1.5">
              <div className="text-[8.5px] uppercase text-dim">Current Price</div>
              <div className="tabular-nums text-[12px] font-semibold text-foreground">
                {usd(forecast.current_price, { compact: true })}
              </div>
              <div className="tabular-nums text-[8.5px] text-dim">{forecast.asof_date}</div>
            </div>
            <div className="rounded-sm border border-border/60 bg-surface/50 px-2 py-1.5">
              <div className="text-[8.5px] uppercase text-dim">
                {modelInfo
                  ? `P(>=+${Number(modelInfo.spike_return_pct.toFixed(1))}%)`
                  : 'Spike Prob'}{' '}
                · τ={forecast.spike_prob_threshold.toFixed(3)}
              </div>
              <div
                className={`tabular-nums text-[12px] font-semibold ${aboveThreshold ? 'text-accent' : 'text-foreground'}`}
              >
                {pct(forecast.spike_prob * 100, false)}
              </div>
              <div className="tabular-nums text-[8.5px] text-dim">
                {modelInfo ? `${modelInfo.spike_base_rate_pct.toFixed(2)}% base · raw` : 'raw prob'}
              </div>
            </div>
          </div>
        )}
      </div>

      {forecast && featureKeys.length > 0 && (
        <div className="p-3">
          <div className="mb-2 flex items-center justify-between text-[10px] uppercase text-dim">
            <span>Model Inputs</span>
            <span>{modelInfo ? 'by importance' : 'snapshot'}</span>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {featureKeys.map((key) => (
              <div
                key={key}
                title={key}
                className="rounded-sm border border-border/60 bg-surface/50 px-2 py-1"
              >
                <div className="truncate text-[8.5px] uppercase text-dim">
                  {FEATURE_LABELS[key] ?? key}
                </div>
                <div className="tabular-nums text-[10.5px] font-semibold text-foreground">
                  {formatFeatureValue(key, forecast.features[key] ?? null, forecast.rarity)}
                </div>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[9px] text-dim">
            Daily quote snapshot only; not executable order-book pricing or a buying signal.
          </p>
        </div>
      )}
    </>
  )
}
