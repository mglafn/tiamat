'use client'

import type { ReactNode } from 'react'
import { apiErrorMessage } from '@/lib/api-client'
import { FEATURE_LABELS } from '@/lib/features'
import { pct, returnTone, usd } from '@/lib/format'
import { useModelInfo } from '@/lib/hooks'
import type { CalibrationBin, LiftBucket, PriceTierSummary } from '@/lib/types'

export function EvalTab() {
  const { data: modelInfo, error: modelError, isLoading: modelLoading } = useModelInfo()

  if (modelLoading && !modelInfo) {
    return <p className="p-3 text-[10.5px] text-dim">Loading evaluation metrics…</p>
  }
  if (!modelInfo) {
    return (
      <p className="p-3 text-[10.5px] text-warn">
        {apiErrorMessage(
          modelError,
          'Evaluation metrics unavailable — verify the API backend and run python -m tiamat.model.',
        )}
      </p>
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

  return (
    <div className="space-y-3 p-3">
      {Boolean(modelError) && (
        <div
          role="status"
          className="rounded-sm border border-warn/30 bg-warn/10 px-2 py-1 text-[9.5px] text-warn"
        >
          Refresh failed — showing previously loaded metrics.
        </div>
      )}

      <div>
        <div className="mb-1.5 flex items-center justify-between text-[10px] uppercase text-dim">
          <span>Split Holdout Metrics</span>
          <span className="tabular-nums">n={modelInfo.test_rows.toLocaleString()}</span>
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          <MetricCell
            label="PR-AUC (threshold-free)"
            value={modelInfo.metrics.pr_auc.toFixed(4)}
            sub={`base >=${Number(modelInfo.spike_return_pct.toFixed(1))}%: ${modelInfo.spike_base_rate_pct.toFixed(2)}%`}
          />
          <MetricCell
            label="Top 100 / Day"
            value={`${modelInfo.metrics.top_100_per_day_pct.toFixed(2)}%`}
            sub={`top 2%: ${modelInfo.metrics.top_2_pct.toFixed(2)}%`}
          />
          <MetricCell
            label={<>Prec / Rec (τ={modelInfo.spike_prob_threshold.toFixed(3)})</>}
            value={`${modelInfo.spike_precision_pct.toFixed(1)}% / ${modelInfo.spike_recall_pct.toFixed(1)}%`}
            sub={`${modelInfo.flagged_count.toLocaleString()} flagged`}
          />
          <MetricCell
            label={`F${modelInfo.f_beta_weight} / Brier`}
            value={`${modelInfo.f_beta_score.toFixed(3)} / ${modelInfo.brier_score.toFixed(5)}`}
            sub={`BSS ${(modelInfo.brier_skill_score * 100).toFixed(1)}% · ECE ${modelInfo.ece_pct.toFixed(3)}pp`}
          />
        </div>
        <p className="mt-1.5 text-[9px] leading-relaxed text-dim">
          Metrics evaluate the time-split model ({modelInfo.train_date_range[0]} →{' '}
          {modelInfo.train_date_range[1]}, test {modelInfo.test_date_range[0]} →{' '}
          {modelInfo.test_date_range[1]}). Live watchlist scores come from the full-data refit (
          {modelInfo.serving_train_rows.toLocaleString()} rows,{' '}
          {modelInfo.serving_train_date_range[0]} → {modelInfo.serving_train_date_range[1]}).
        </p>
      </div>

      <div>
        <div className="mb-1 text-[10px] uppercase text-dim">vs. Volatility Baselines</div>
        <div className="grid grid-cols-[minmax(0,1fr)_3.2rem_3.1rem_3.1rem_3.5rem] gap-1 border-b border-border/60 pb-1 text-[8.5px] uppercase text-dim">
          <span>Model</span>
          <span className="text-right">PR-AUC</span>
          <span className="text-right">Top20%</span>
          <span className="text-right">Top2%</span>
          <span className="text-right">Top100/d</span>
        </div>
        <div className="divide-y divide-border/30">
          {baselineRows.map((row, idx) => (
            <div
              key={row.label}
              className="grid grid-cols-[minmax(0,1fr)_3.2rem_3.1rem_3.1rem_3.5rem] gap-1 py-1 text-[9.5px] tabular-nums"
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

      {modelInfo.calibration_bins.length > 0 && (
        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] uppercase text-dim">
            <span>Calibration (Holdout)</span>
            <span className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-1.5 w-2 rounded-[1px] bg-dim/70" />
                Pred
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-1.5 w-2 rounded-[1px] bg-accent/80" />
                Actual
              </span>
              <span>· n</span>
            </span>
          </div>
          <CalibrationList bins={modelInfo.calibration_bins} />
          <p className="mt-1 text-[8.5px] text-dim">
            Overall weighted ECE is low because most rows sit in 0–5%; inspect the higher bins.
          </p>
        </div>
      )}

      {grossPreset && marketPreset && (
        <div className="rounded-sm border border-warn/30 bg-warn/5 p-2">
          <div className="mb-1 text-[9.5px] font-semibold uppercase text-warn">
            After-Fee Reality (Flagged Picks)
          </div>
          <p className="mb-1.5 text-[9px] text-dim">
            Gross mean{' '}
            <strong className={returnTone(grossPreset.mean_return_pct)}>
              {pct(grossPreset.mean_return_pct)}
            </strong>{' '}
            ({grossPreset.win_rate_pct.toFixed(1)}% win) drops to{' '}
            <strong className={returnTone(marketPreset.mean_return_pct)}>
              {pct(marketPreset.mean_return_pct)}
            </strong>{' '}
            ({marketPreset.win_rate_pct.toFixed(1)}% win) after Marketplace fees (
            {marketPreset.fee_pct.toFixed(2)}% + {usd(marketPreset.flat_usd)}). This is a watchlist,
            not a profitable trading strategy.
          </p>
          <FeeTierTable tiers={modelInfo.entry_price_tiers} />
        </div>
      )}

      {modelInfo.lift_buckets.length > 0 && (
        <div>
          <div className="mb-1 flex items-center justify-between text-[10px] uppercase text-dim">
            <span>Quintile Lift</span>
            <span>{`>=${Number(modelInfo.spike_return_pct.toFixed(1))}% · Mean · n`}</span>
          </div>
          <LiftChart buckets={modelInfo.lift_buckets} />
        </div>
      )}

      {Object.keys(modelInfo.feature_importances).length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[10px] uppercase text-dim">
            <span>Feature Importances</span>
            <span>all {Object.keys(modelInfo.feature_importances).length}</span>
          </div>
          <ImportanceBars importances={modelInfo.feature_importances} />
        </div>
      )}

      <p className="border-t border-border/60 pt-2 text-[9px] leading-relaxed text-dim">
        Daily quotes only (no order-book depth, condition tiers, shipping, or $75 fee cap).
      </p>
    </div>
  )
}

function MetricCell({ label, value, sub }: { label: ReactNode; value: string; sub?: string }) {
  return (
    <div className="rounded-sm border border-border/60 bg-surface/50 px-2 py-1.5">
      <div className="text-[8.5px] uppercase text-dim">{label}</div>
      <div className="tabular-nums text-[11px] font-semibold text-foreground">{value}</div>
      {sub && <div className="tabular-nums text-[8.5px] text-dim">{sub}</div>}
    </div>
  )
}

function CalibrationList({ bins }: { bins: readonly CalibrationBin[] }) {
  const maxPct = Math.max(10, ...bins.flatMap((b) => [b.pred_pct, b.actual_pct]))
  return (
    <div className="space-y-1">
      {bins.map((b) => (
        <div
          key={b.label}
          className="grid grid-cols-[3.4rem_minmax(0,1fr)_2.9rem_2.9rem_3.4rem] items-center gap-1 text-[9px] tabular-nums"
        >
          <span className="text-dim">{b.label}</span>
          <div className="space-y-0.5">
            <div className="h-1 rounded-[1px] bg-surface-2">
              <div
                className="h-full rounded-[1px] bg-dim/70"
                style={{ width: `${Math.max(2, (b.pred_pct / maxPct) * 100)}%` }}
              />
            </div>
            <div className="h-1 rounded-[1px] bg-surface-2">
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
    <div className="space-y-0.5 text-[8.5px] tabular-nums">
      <div className="grid grid-cols-[3.2rem_2.8rem_minmax(0,1fr)_minmax(0,1fr)] gap-1 text-dim uppercase">
        <span>Tier</span>
        <span className="text-right">n</span>
        <span className="text-right">Gross</span>
        <span className="text-right">Mktplace</span>
      </div>
      {tiers.map((tier) => {
        const gross = tier.fee_presets.find((p) => p.preset === 'gross')
        const mkt = tier.fee_presets.find((p) => p.preset === 'marketplace')
        return (
          <div
            key={tier.tier}
            className="grid grid-cols-[3.2rem_2.8rem_minmax(0,1fr)_minmax(0,1fr)] gap-1"
          >
            <span className="text-muted-foreground">{tier.tier}</span>
            <span className="text-right text-dim">{tier.count.toLocaleString()}</span>
            <span
              className={`text-right ${gross ? returnTone(gross.mean_return_pct) : 'text-dim'}`}
            >
              {gross ? `${pct(gross.mean_return_pct)} / ${gross.win_rate_pct.toFixed(0)}%` : '—'}
            </span>
            <span className={`text-right ${mkt ? returnTone(mkt.mean_return_pct) : 'text-dim'}`}>
              {mkt ? `${pct(mkt.mean_return_pct)} / ${mkt.win_rate_pct.toFixed(0)}%` : '—'}
            </span>
          </div>
        )
      })}
    </div>
  )
}

function LiftChart({ buckets }: { buckets: readonly LiftBucket[] }) {
  const maxRate = Math.max(1, ...buckets.map((b) => b.spike_rate_pct))
  return (
    <div className="space-y-1">
      {buckets.map((b) => {
        const widthPct = b.spike_rate_pct > 0 ? Math.max(3, (b.spike_rate_pct / maxRate) * 100) : 0
        return (
          <div
            key={b.bucket}
            className="grid grid-cols-[1.4rem_minmax(0,1fr)_3.1rem_3.4rem_3.8rem] items-center gap-1 text-[9px] tabular-nums"
            title={`${b.label}: p=[${b.prob_min.toFixed(3)}, ${b.prob_max.toFixed(3)}], med=${pct(b.median_return_pct)}`}
          >
            <span className="text-dim">{b.label}</span>
            <div className="h-2 rounded-[1px] bg-surface-2">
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
    <div className="space-y-1">
      {entries.map(([name, val]) => (
        <div
          key={name}
          className="grid grid-cols-[minmax(0,1fr)_4.5rem_2.6rem] items-center gap-1.5 text-[9.5px]"
          title={name}
        >
          <span className="truncate text-muted-foreground">{FEATURE_LABELS[name] ?? name}</span>
          <div className="h-1.5 rounded-[1px] bg-surface-2">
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
