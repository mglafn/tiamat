'use client'

import { apiErrorMessage } from '@/lib/api-client'
import { FEATURE_LABELS } from '@/lib/features'
import { pct, returnTone, usd } from '@/lib/format'
import { useModelInfo } from '@/lib/hooks'
import type { CalibrationBin, FeePresetSummary, LiftBucket, PriceTierSummary } from '@/lib/types'

function formatTierOutcome(preset: FeePresetSummary | undefined): string {
  return preset ? `${pct(preset.mean_return_pct)} / ${preset.win_rate_pct.toFixed(0)}%` : '—'
}

export default function ModelPage() {
  const { data: modelInfo, error: modelError, isLoading: modelLoading } = useModelInfo()

  if (modelLoading && !modelInfo) {
    return (
      <main className="mx-auto w-full max-w-5xl px-4 py-8 text-sm text-dim">
        Loading evaluation metrics…
      </main>
    )
  }

  if (!modelInfo) {
    return (
      <main className="mx-auto w-full max-w-5xl px-4 py-8 text-sm text-warn">
        {apiErrorMessage(
          modelError,
          'Evaluation metrics unavailable — verify the API backend and run python -m tiamat.model.',
        )}
      </main>
    )
  }

  const baselineRows = [
    { label: `Full (${Object.keys(modelInfo.feature_importances).length})`, m: modelInfo.metrics },
    ...(modelInfo.baselines.xgb_vol_only
      ? [{ label: 'XGB Vol-14D', m: modelInfo.baselines.xgb_vol_only }]
      : []),
    ...(modelInfo.baselines.raw_vol_14d
      ? [{ label: 'Raw Vol-14D', m: modelInfo.baselines.raw_vol_14d }]
      : []),
  ]
  const grossPreset = modelInfo.fee_presets.find((p) => p.preset === 'gross')
  const marketPreset = modelInfo.fee_presets.find((p) => p.preset === 'marketplace')
  const pBase = modelInfo.spike_base_rate_pct / 100
  const brierGuessingAvg = pBase * (1 - pBase)
  const targetPct = Number(modelInfo.spike_return_pct.toFixed(1))

  return (
    <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-6 text-sm sm:px-6">
      {Boolean(modelError) && (
        <div
          role="status"
          className="rounded-sm border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn"
        >
          Refresh failed — showing previously loaded metrics.
        </div>
      )}

      <header className="space-y-1.5 border-b border-border-strong pb-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="text-lg font-bold text-foreground">Model Evaluation</h1>
          <span className="tabular-nums text-xs text-dim">
            Holdout n={modelInfo.test_rows.toLocaleString()}
          </span>
        </div>
        <p className="text-sm text-muted-foreground">
          Out-of-sample evaluation of the 7-day spike classifier (+{targetPct}% target). Historical
          performance does not predict future returns.
        </p>
      </header>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-foreground">Holdout Summary</h2>
        <p className="text-sm text-muted-foreground">
          In testing, rows scoring {(modelInfo.spike_prob_threshold * 100).toFixed(1)}% or higher
          were flagged. {modelInfo.spike_precision_pct.toFixed(1)}% of them spiked, compared with{' '}
          {modelInfo.spike_base_rate_pct.toFixed(1)}% of all rows.
        </p>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <MetricCard
            label="PR-AUC"
            value={modelInfo.metrics.pr_auc.toFixed(4)}
            sub={`Base rate: ${modelInfo.spike_base_rate_pct.toFixed(2)}%`}
          />
          <MetricCard
            label="Top 100 / Day"
            value={`${modelInfo.metrics.top_100_per_day_pct.toFixed(2)}%`}
            sub={`Top 2%: ${modelInfo.metrics.top_2_pct.toFixed(2)}%`}
          />
          <MetricCard
            label="Precision / Recall"
            value={`${modelInfo.spike_precision_pct.toFixed(1)}% / ${modelInfo.spike_recall_pct.toFixed(1)}%`}
            sub={`${modelInfo.flagged_count.toLocaleString()} flagged`}
          />
          <MetricCard
            label={`Brier / F${modelInfo.f_beta_weight}`}
            value={`${modelInfo.brier_score.toFixed(4)} / ${modelInfo.f_beta_score.toFixed(3)}`}
            sub={`${brierGuessingAvg.toFixed(4)} avg baseline`}
          />
        </div>

        <p className="text-sm text-muted-foreground">
          Brier score {modelInfo.brier_score.toFixed(4)} vs. {brierGuessingAvg.toFixed(4)} guessing
          the average (lower is better).
        </p>
        <p className="text-xs leading-relaxed text-dim">
          Split evaluation trained on {modelInfo.train_date_range[0]} →{' '}
          {modelInfo.train_date_range[1]} and tested on {modelInfo.test_date_range[0]} →{' '}
          {modelInfo.test_date_range[1]}. Live watchlist scores come from the full-data refit (
          {modelInfo.serving_train_rows.toLocaleString()} rows,{' '}
          {modelInfo.serving_train_date_range[0]} → {modelInfo.serving_train_date_range[1]}).
        </p>
      </section>

      <section className="space-y-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">
            Comparison to Volatility Baselines
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Using all 10 features outperforms both a volatility-only model and raw 14-day volatility
            at every ranking cutoff.
          </p>
        </div>

        <div className="overflow-x-auto rounded-sm border border-border-strong bg-panel p-3">
          <div className="grid min-w-115 grid-cols-[minmax(0,1fr)_5.5rem_5rem_5rem_5.5rem] gap-2 border-b border-border/60 pb-2 text-xs uppercase text-dim">
            <span>Model</span>
            <span className="text-right">PR-AUC</span>
            <span className="text-right">Top 20%</span>
            <span className="text-right">Top 2%</span>
            <span className="text-right">Top 100/d</span>
          </div>
          <div className="divide-y divide-border/40">
            {baselineRows.map((row, idx) => (
              <div
                key={row.label}
                className="grid min-w-115 grid-cols-[minmax(0,1fr)_5.5rem_5rem_5rem_5.5rem] gap-2 py-2 text-sm tabular-nums"
              >
                <span className={idx === 0 ? 'font-semibold text-accent' : 'text-muted-foreground'}>
                  {row.label}
                </span>
                <span className="text-right text-foreground">{row.m.pr_auc.toFixed(4)}</span>
                <span className="text-right text-dim">{row.m.top_20_pct.toFixed(1)}%</span>
                <span className="text-right text-foreground">{row.m.top_2_pct.toFixed(1)}%</span>
                <span
                  className={`text-right ${idx === 0 ? 'font-semibold text-accent' : 'text-dim'}`}
                >
                  {row.m.top_100_per_day_pct.toFixed(1)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {grossPreset && marketPreset && (
        <section className="space-y-3 rounded-sm border border-warn/30 bg-warn/5 p-4">
          <div>
            <h2 className="text-base font-semibold text-warn">After-Fee Reality (Flagged Picks)</h2>
            <p className="mt-1 text-sm text-foreground">
              Gross mean{' '}
              <strong className={returnTone(grossPreset.mean_return_pct)}>
                {pct(grossPreset.mean_return_pct)}
              </strong>{' '}
              ({grossPreset.win_rate_pct.toFixed(1)}% win) drops to{' '}
              <strong className={returnTone(marketPreset.mean_return_pct)}>
                {pct(marketPreset.mean_return_pct)}
              </strong>{' '}
              ({marketPreset.win_rate_pct.toFixed(1)}% win) after Marketplace fees (
              {marketPreset.fee_pct.toFixed(2)}% + {usd(marketPreset.flat_usd)}). This is a
              watchlist, not a profitable trading strategy.
            </p>
          </div>
          <FeeTierTable tiers={modelInfo.entry_price_tiers} />
        </section>
      )}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
        {modelInfo.calibration_bins.length > 0 && (
          <section className="space-y-3">
            <div>
              <h2 className="text-base font-semibold text-foreground">Probability Calibration</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Predicted probabilities align closely with observed holdout spike rates across the
                six probability bands.
              </p>
            </div>
            <div className="rounded-sm border border-border-strong bg-panel p-3">
              <div className="mb-2 flex items-center justify-between text-xs uppercase text-dim">
                <span>Band</span>
                <span className="flex items-center gap-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block h-2 w-2.5 rounded-[1px] bg-dim/70" />
                    Pred
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block h-2 w-2.5 rounded-[1px] bg-accent/80" />
                    Actual
                  </span>
                  <span>· Rows</span>
                </span>
              </div>
              <CalibrationList bins={modelInfo.calibration_bins} />
            </div>
          </section>
        )}

        {modelInfo.lift_buckets.length > 0 && (
          <section className="space-y-3">
            <div>
              <h2 className="text-base font-semibold text-foreground">Quintile Lift</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Higher-scoring quintiles capture sharply higher spike rates than the lower bands.
              </p>
            </div>
            <div className="rounded-sm border border-border-strong bg-panel p-3">
              <div className="mb-2 flex items-center justify-between text-xs uppercase text-dim">
                <span>Quintile</span>
                <span>{`>=+${targetPct}% · Mean · Rows`}</span>
              </div>
              <LiftChart buckets={modelInfo.lift_buckets} />
            </div>
          </section>
        )}
      </div>

      {Object.keys(modelInfo.feature_importances).length > 0 && (
        <section className="space-y-3">
          <div>
            <h2 className="text-base font-semibold text-foreground">Feature Importances</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Share of tree splits across all {Object.keys(modelInfo.feature_importances).length}{' '}
              model inputs (descriptive of model splits, not causal).
            </p>
          </div>
          <div className="rounded-sm border border-border-strong bg-panel p-4">
            <ImportanceBars importances={modelInfo.feature_importances} />
          </div>
        </section>
      )}

      <footer className="border-t border-border/60 pt-4 text-xs leading-relaxed text-dim">
        Daily quotes only—order-book depth, condition tiers, inventory, shipping, taxes, and the $75
        per-item marketplace commission cap are not modeled.
      </footer>
    </main>
  )
}

function MetricCard({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-sm border border-border/60 bg-surface/60 px-3 py-2.5">
      <div className="text-xs uppercase text-dim">{label}</div>
      <div className="mt-1 tabular-nums text-base font-semibold text-foreground">{value}</div>
      <div className="mt-0.5 tabular-nums text-xs text-dim">{sub}</div>
    </div>
  )
}

function CalibrationList({ bins }: { bins: readonly CalibrationBin[] }) {
  const maxPct = Math.max(10, ...bins.flatMap((b) => [b.pred_pct, b.actual_pct]))
  return (
    <div className="space-y-2">
      {bins.map((b) => (
        <div
          key={b.label}
          className="grid grid-cols-[4.25rem_minmax(0,1fr)_3.75rem_3.75rem_4.5rem] items-center gap-2 text-xs tabular-nums"
        >
          <span className="text-dim">{b.label}</span>
          <div className="space-y-1">
            <div className="h-1.5 rounded-[1px] bg-surface-2">
              <div
                className="h-full rounded-[1px] bg-dim/70"
                style={{ width: `${Math.max(2, (b.pred_pct / maxPct) * 100)}%` }}
              />
            </div>
            <div className="h-1.5 rounded-[1px] bg-surface-2">
              <div
                className="h-full rounded-[1px] bg-accent/80"
                style={{ width: `${Math.max(2, (b.actual_pct / maxPct) * 100)}%` }}
              />
            </div>
          </div>
          <span className="text-right text-dim">{b.pred_pct.toFixed(1)}%</span>
          <span className="text-right font-semibold text-foreground">
            {b.actual_pct.toFixed(1)}%
          </span>
          <span className="text-right text-dim">{b.count.toLocaleString()}</span>
        </div>
      ))}
    </div>
  )
}

function FeeTierTable({ tiers }: { tiers: readonly PriceTierSummary[] }) {
  return (
    <div className="overflow-x-auto">
      <div className="min-w-95 space-y-1.5 text-sm tabular-nums">
        <div className="grid grid-cols-[4.5rem_4rem_minmax(0,1fr)_minmax(0,1fr)] gap-2 text-xs uppercase text-dim">
          <span>Tier</span>
          <span className="text-right">Rows</span>
          <span className="text-right">Gross (Mean / Win)</span>
          <span className="text-right">Marketplace (Mean / Win)</span>
        </div>
        {tiers.map((tier) => {
          const gross = tier.fee_presets.find((p) => p.preset === 'gross')
          const mkt = tier.fee_presets.find((p) => p.preset === 'marketplace')
          const grossTone = gross ? returnTone(gross.mean_return_pct) : 'text-dim'
          const mktTone = mkt ? returnTone(mkt.mean_return_pct) : 'text-dim'
          return (
            <div
              key={tier.tier}
              className="grid grid-cols-[4.5rem_4rem_minmax(0,1fr)_minmax(0,1fr)] gap-2 border-t border-border/30 pt-1.5"
            >
              <span className="text-muted-foreground">{tier.tier}</span>
              <span className="text-right text-dim">{tier.count.toLocaleString()}</span>
              <span className={`text-right ${grossTone}`}>{formatTierOutcome(gross)}</span>
              <span className={`text-right ${mktTone}`}>{formatTierOutcome(mkt)}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function LiftChart({ buckets }: { buckets: readonly LiftBucket[] }) {
  const maxRate = Math.max(1, ...buckets.map((b) => b.spike_rate_pct))
  return (
    <div className="space-y-2">
      {buckets.map((b) => {
        const widthPct = b.spike_rate_pct > 0 ? Math.max(3, (b.spike_rate_pct / maxRate) * 100) : 0
        return (
          <div
            key={b.bucket}
            className="grid grid-cols-[2rem_minmax(0,1fr)_3.75rem_4.25rem_4.75rem] items-center gap-2 text-xs tabular-nums"
            title={`${b.label}: p=[${b.prob_min.toFixed(3)}, ${b.prob_max.toFixed(3)}], med=${pct(b.median_return_pct)}`}
          >
            <span className="text-dim">{b.label}</span>
            <div className="h-2.5 rounded-[1px] bg-surface-2">
              <div
                className="h-full rounded-[1px] bg-accent/80"
                style={{ width: `${widthPct}%` }}
              />
            </div>
            <span className="text-right font-semibold text-foreground">
              {b.spike_rate_pct.toFixed(2)}%
            </span>
            <span className={`text-right ${returnTone(b.mean_return_pct)}`}>
              {pct(b.mean_return_pct)}
            </span>
            <span className="text-right text-dim">{b.count.toLocaleString()}</span>
          </div>
        )
      })}
    </div>
  )
}

function ImportanceBars({ importances }: { importances: Record<string, number> }) {
  const entries = Object.entries(importances)
  const maxVal = Math.max(0.01, ...entries.map(([, val]) => val))
  return (
    <div className="grid grid-cols-1 gap-x-8 gap-y-2.5 sm:grid-cols-2">
      {entries.map(([name, val]) => (
        <div
          key={name}
          className="grid grid-cols-[8.5rem_minmax(0,1fr)_3.5rem] items-center gap-2 text-sm"
          title={name}
        >
          <span className="truncate text-muted-foreground">{FEATURE_LABELS[name] ?? name}</span>
          <div className="h-2 rounded-[1px] bg-surface-2">
            <div
              className="h-full rounded-[1px] bg-accent/80"
              style={{ width: `${val > 0 ? Math.max(2, (val / maxVal) * 100) : 0}%` }}
            />
          </div>
          <span className="tabular-nums text-right text-dim">{(val * 100).toFixed(1)}%</span>
        </div>
      ))}
    </div>
  )
}
