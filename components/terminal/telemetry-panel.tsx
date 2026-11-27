'use client'

import { useMemo, useState } from 'react'
import { AlertTriangle, Sliders } from 'lucide-react'
import { FEE_CONSTANTS } from '@/lib/constants'
import { runEconomics, type EconInputs } from '@/lib/economics'
import { pct, shortUuid, signedUsd, usd } from '@/lib/format'
import { useForecast, useSummary } from '@/lib/hooks'
import { DISPLAY_THRESHOLDS, POLICY_MIRRORS } from '@/lib/policy'
import type { PredictionResponse } from '@/lib/types'
import { PanelHeader, SegmentedControl } from './primitives'
import { WaterfallChart } from './waterfall-chart'

interface TelemetryPanelProps {
  uuid: string | null
  selectedFinish?: string
}

interface ExecutionControlsState {
  pro: boolean
  hurdle: number
  taxRate: number
  freight: number
  kappa: number
}

const DEFAULT_CONTROLS: ExecutionControlsState = {
  pro: false,
  hurdle: POLICY_MIRRORS.DEFAULT_ROI_HURDLE_PCT,
  taxRate: POLICY_MIRRORS.DEFAULT_TAX_RATE_PCT,
  freight: 0.0,
  // PLACEHOLDER (HQ-03): Uniform scalar mirrored from condition.py
  kappa: POLICY_MIRRORS.DEFAULT_KAPPA_PCT,
}

const SELLER_TIER_OPTIONS = [
  {
    value: 'standard',
    label: `DIRECT (${(FEE_CONSTANTS.DIRECT_COMMISSION * 100).toFixed(2)}%)`,
  },
  {
    value: 'pro',
    label: `DIRECT PRO (+${(FEE_CONSTANTS.PRO_FEE * 100).toFixed(1)}%)`,
  },
] as const

function toEconInputs(
  forecast: PredictionResponse,
  controls: ExecutionControlsState
): EconInputs {
  return {
    exitPrice: forecast.predicted_7d_price,
    acqPrice: forecast.current_price,
    pro: controls.pro,
    taxRate: controls.taxRate / 100,
    freightPerUnit: controls.freight,
    kappa: controls.kappa / 100,
    hurdlePct: controls.hurdle,
  }
}

export function TelemetryPanel({ uuid, selectedFinish = 'normal' }: TelemetryPanelProps) {
  const { data: summary } = useSummary(uuid)
  const { data: forecast } = useForecast(uuid, selectedFinish)

  const [controls, setControls] = useState<ExecutionControlsState>(DEFAULT_CONTROLS)
  const [activeTab, setActiveTab] = useState<'waterfall' | 'sensitivity'>('waterfall')

  const { pro, hurdle, freight } = controls
  const name = summary?.name ?? (uuid ? shortUuid(uuid) : null)
  const setCode = summary?.set_code ?? '—'
  const collectorNum = summary?.collector_number ? `#${summary.collector_number}` : ''

  const econ = useMemo(() => {
    if (!forecast || forecast.current_price <= 0) return null
    return runEconomics(toEconInputs(forecast, controls))
  }, [forecast, controls])

  const deadZoneMax = pro
    ? FEE_CONSTANTS.DIRECT_DEAD_ZONE_MAX_PRO
    : FEE_CONSTANTS.DIRECT_DEAD_ZONE_MAX
  const isDeadZone =
    forecast?.is_dead_zone_clamped ||
    (econ &&
      econ.exitPrice >= FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN &&
      econ.exitPrice <= deadZoneMax)

  const sensitivityMatrix = useMemo(() => {
    if (!forecast || forecast.current_price <= 0) return []
    return DISPLAY_THRESHOLDS.SENSITIVITY_TAX_PCTS.map((tax) =>
      DISPLAY_THRESHOLDS.SENSITIVITY_KAPPA_PCTS.map((k) => {
        const res = runEconomics(
          toEconInputs(forecast, { pro, hurdle, freight, taxRate: tax, kappa: k })
        )
        return {
          tax,
          kappa: k,
          profit: res.netProfit,
          roi: res.netRoiPct,
          clears: res.clearsHurdle,
        }
      })
    )
  }, [forecast, pro, freight, hurdle])

  const updateControl = <K extends keyof ExecutionControlsState>(
    key: K,
    value: ExecutionControlsState[K]
  ) => {
    setControls((prev) => ({ ...prev, [key]: value }))
  }

  return (
    <section
      className="flex min-h-0 flex-col border-l border-border-strong bg-panel"
      aria-label="Unit economics and execution telemetry"
    >
      <PanelHeader
        title="Unit Economics"
        right={
          econ && (
            <span
              className={`tnum font-mono text-[10px] font-bold ${
                econ.clearsHurdle ? 'text-up' : 'text-down'
              }`}
            >
              {econ.clearsHurdle ? 'CLEARS HURDLE' : 'BELOW HURDLE'}
            </span>
          )
        }
      />

      <div className="min-h-0 flex-1 overflow-y-auto">
        {!uuid && <p className="p-3 text-[11px] text-dim">No asset selected.</p>}

        {uuid && (
          <>
            <div className="border-b border-border/60 bg-surface/40 p-3 font-mono">
              <div className="flex items-center justify-between text-[10px] uppercase text-dim">
                <span>Selected Card</span>
                {collectorNum && <span className="text-dim">{collectorNum}</span>}
              </div>
              <div className="mt-0.5 text-pretty text-[13px] font-semibold text-accent">{name}</div>
              <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-0.5 text-[10px]">
                <span className="text-dim">
                  Finish <span className="font-semibold capitalize text-foreground">{selectedFinish}</span>
                </span>
                <span className="text-dim">
                  Set <span className="font-semibold text-foreground">{setCode}</span>
                </span>
                {summary?.edhrec_rank != null && (
                  <span className="text-dim">
                    EDHREC{' '}
                    <span className="font-semibold text-up">
                      #{summary.edhrec_rank.toLocaleString()}
                    </span>
                  </span>
                )}
              </div>
            </div>

            {!econ ? (
              <div className="m-3 rounded-sm border border-warn/30 bg-warn/5 p-3 font-mono">
                <div className="flex items-center justify-between text-[10px] uppercase">
                  <span className="font-semibold text-warn">Execution Halted</span>
                  <span className="text-[9px] text-dim">CODE: ILLIQUID</span>
                </div>
                <p className="mt-1 text-[10px] leading-relaxed text-dim">
                  Zero active order book depth on tracked marketplaces. Automated Direct/SYP
                  fulfillment and margin routing are offline for this variant.
                </p>
              </div>
            ) : (
              <>
                <div className="flex border-b border-border font-mono text-[10px] uppercase">
                  <button
                    type="button"
                    onClick={() => setActiveTab('waterfall')}
                    className={`flex-1 py-1.5 font-semibold transition-colors ${
                      activeTab === 'waterfall'
                        ? 'border-b-2 border-accent bg-surface text-accent'
                        : 'text-dim hover:text-foreground'
                    }`}
                  >
                    Fee Waterfall
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('sensitivity')}
                    className={`flex-1 py-1.5 font-semibold transition-colors ${
                      activeTab === 'sensitivity'
                        ? 'border-b-2 border-accent bg-surface text-accent'
                        : 'text-dim hover:text-foreground'
                    }`}
                  >
                    Sensitivity Matrix
                  </button>
                </div>

                {activeTab === 'waterfall' && (
                  <div className="border-b border-border/60 p-3 font-mono">
                    <div className="mb-2 flex items-center justify-between text-[10px] uppercase text-dim">
                      <span>Fee Decomposition</span>
                      <span className="tnum text-warn">{econ.feeLoadPct.toFixed(1)}% load</span>
                    </div>
                    <WaterfallChart steps={econ.steps} />
                  </div>
                )}

                {activeTab === 'sensitivity' && <SensitivityMatrix rows={sensitivityMatrix} />}

                {isDeadZone && <DeadZoneNotice deadZoneMax={deadZoneMax} />}

                <div className="border-b border-border/60 p-3 font-mono">
                  <div className="grid grid-cols-2 gap-2">
                    <VerdictCell
                      label="Net Payout"
                      value={usd(econ.netPayout, { compact: true })}
                      tone="text-foreground"
                    />
                    <VerdictCell
                      label="Landed Basis"
                      value={usd(econ.landedBasis, { compact: true })}
                      tone="text-muted-foreground"
                    />
                    <VerdictCell
                      label="Net Profit / Unit"
                      value={signedUsd(econ.netProfit)}
                      tone={econ.netProfit >= 0 ? 'text-up' : 'text-down'}
                    />
                    <VerdictCell
                      label="Net ROI"
                      value={pct(econ.netRoiPct)}
                      tone={
                        econ.clearsHurdle ? 'text-up' : econ.netRoiPct >= 0 ? 'text-warn' : 'text-down'
                      }
                      big
                    />
                  </div>

                  <div className="mt-3">
                    <div className="mb-1 flex items-center justify-between text-[9px] uppercase text-dim">
                      <span>ROI vs Hurdle</span>
                      <span className="tnum">
                        {pct(econ.netRoiPct)} / {hurdle.toFixed(0)}%
                      </span>
                    </div>
                    <HurdleGauge roi={econ.netRoiPct} hurdle={hurdle} />
                    <div className="mt-1.5 flex items-center justify-between text-[9px] text-dim">
                      <span>
                        Breakeven exit:{' '}
                        <span className="tnum text-muted-foreground">
                          {usd(econ.breakevenExit, { compact: true })}
                        </span>
                      </span>
                      <span>
                        Gross margin:{' '}
                        <span className="tnum text-muted-foreground">
                          {pct(econ.grossMarginPct, false)}
                        </span>
                      </span>
                    </div>
                  </div>
                </div>

                <ExecutionControls controls={controls} onChange={updateControl} />
              </>
            )}
          </>
        )}
      </div>
    </section>
  )
}

interface SensitivityCell {
  tax: number
  kappa: number
  profit: number
  roi: number
  clears: boolean
}

function SensitivityMatrix({ rows }: { rows: SensitivityCell[][] }) {
  return (
    <div className="border-b border-border/60 p-3 font-mono">
      <div className="mb-2 flex items-center justify-between text-[10px] uppercase text-dim">
        <span>Net Profit Matrix (Tax vs κ)</span>
        <span className="text-[9px] text-dim">3x3 Scenario</span>
      </div>
      <div className="grid grid-cols-4 gap-1 text-[9.5px]">
        <div className="text-dim">Tax \ κ</div>
        {DISPLAY_THRESHOLDS.SENSITIVITY_KAPPA_PCTS.map((k) => (
          <div key={k} className="text-center font-bold text-foreground">
            {k.toFixed(1)}%
          </div>
        ))}
        {rows.map((row, rIdx) => (
          <div key={rIdx} className="contents">
            <div className="flex items-center font-bold text-dim">{row[0].tax}%</div>
            {row.map((cell, cIdx) => (
              <div
                key={cIdx}
                className={`flex flex-col items-center justify-center rounded-[2px] p-1 text-center font-bold ${
                  cell.profit >= 0
                    ? cell.clears
                      ? 'border border-up/30 bg-up/20 text-up'
                      : 'border border-warn/25 bg-warn/15 text-warn'
                    : 'border border-down/30 bg-down/20 text-down'
                }`}
              >
                <span>{signedUsd(cell.profit)}</span>
                <span className="text-[8px] opacity-75">{pct(cell.roi)}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

function DeadZoneNotice({ deadZoneMax }: { deadZoneMax: number }) {
  return (
    <div className="mx-3 mt-3 rounded-sm border border-warn/40 bg-warn/10 p-2.5 font-mono text-[10px] text-warn">
      <div className="flex items-center gap-1.5 font-bold uppercase">
        <AlertTriangle className="h-3.5 w-3.5" />
        <span>
          [${FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN.toFixed(2)}, ${deadZoneMax.toFixed(2)}] Dead-Zone
          Cliff Triggered
        </span>
      </div>
      <p className="mt-1 text-[9.5px] leading-relaxed text-dim">
        Target exit price intersects the fixed ${FEE_CONSTANTS.DIRECT_FIXED_USD.toFixed(2)} step-up
        commission cliff. Payout clamped to ${FEE_CONSTANTS.DIRECT_TIER1_MAX_USD.toFixed(2)} to
        eliminate severe marginal drag.
      </p>
      <div className="mt-2 h-9 w-full border-b border-l border-warn/30">
        <svg viewBox="0 0 100 30" className="h-full w-full overflow-visible">
          <path d="M 0,22 L 48,8 L 50,26 L 100,6" fill="none" stroke="var(--warn)" strokeWidth="1.5" />
          <circle cx="48" cy="8" r="2.5" fill="var(--up)" />
          <circle cx="50" cy="26" r="2.5" fill="var(--down)" />
          <text x="48" y="5" fontSize="6" fill="var(--up)" textAnchor="middle">
            $2.49 ($1.25)
          </text>
          <text x="65" y="28" fontSize="6" fill="var(--down)" textAnchor="middle">
            $2.50 ($1.09)
          </text>
        </svg>
      </div>
    </div>
  )
}

function ExecutionControls({
  controls,
  onChange,
}: {
  controls: ExecutionControlsState
  onChange: <K extends keyof ExecutionControlsState>(key: K, value: ExecutionControlsState[K]) => void
}) {
  return (
    <div className="p-3 font-mono">
      <div className="mb-2.5 flex items-center justify-between text-[10px] uppercase text-dim">
        <span className="flex items-center gap-1">
          <Sliders className="h-3 w-3 text-accent" />
          <span>Execution Parameters</span>
        </span>
      </div>

      <div className="mb-2 flex items-center justify-between">
        <span className="text-[10px] uppercase text-dim">Seller Tier</span>
        <SegmentedControl
          options={SELLER_TIER_OPTIONS}
          value={controls.pro ? 'pro' : 'standard'}
          onChange={(tier) => onChange('pro', tier === 'pro')}
          inactiveTone="muted"
          className="text-[10px]"
          buttonClassName="px-2"
        />
      </div>

      <Slider
        label="ROI Hurdle"
        value={controls.hurdle}
        min={0}
        max={40}
        step={1}
        suffix="%"
        onChange={(v) => onChange('hurdle', v)}
      />
      <Slider
        label="Sales Tax"
        value={controls.taxRate}
        min={0}
        max={12}
        step={0.5}
        suffix="%"
        onChange={(v) => onChange('taxRate', v)}
      />
      <Slider
        label="Outbound Freight"
        value={controls.freight}
        min={0}
        max={0.5}
        step={0.01}
        prefix="$"
        onChange={(v) => onChange('freight', v)}
      />
      <Slider
        label="Intake Grade SLA"
        value={controls.kappa}
        min={80}
        max={100}
        step={0.5}
        suffix="%"
        onChange={(v) => onChange('kappa', v)}
      />
    </div>
  )
}

function HurdleGauge({ roi, hurdle }: { roi: number; hurdle: number }) {
  const lo = Math.min(-10, roi - 5)
  const hi = Math.max(hurdle + 10, roi + 5, 20)
  const range = hi - lo
  const posOf = (v: number) => Math.min(100, Math.max(0, ((v - lo) / range) * 100))

  const roiPos = posOf(roi)
  const hurdlePos = posOf(hurdle)
  const zeroPos = posOf(0)
  const clears = roi >= hurdle

  return (
    <div className="relative h-2.5 rounded-full bg-surface-2">
      <div className="absolute inset-y-0 w-px bg-border-strong" style={{ left: `${zeroPos}%` }} />
      <div
        className={`absolute inset-y-0 rounded-full ${
          clears ? 'bg-up/60' : roi >= 0 ? 'bg-warn/60' : 'bg-down/60'
        }`}
        style={{ left: `${Math.min(zeroPos, roiPos)}%`, width: `${Math.abs(roiPos - zeroPos)}%` }}
      />
      <div
        className="absolute -bottom-0.5 -top-0.5 w-0.5 bg-accent"
        style={{ left: `${hurdlePos}%` }}
        title="Hurdle"
      />
      <div
        className={`absolute top-1/2 h-3.5 w-1 -translate-y-1/2 rounded-full ${
          clears ? 'bg-up' : roi >= 0 ? 'bg-warn' : 'bg-down'
        }`}
        style={{ left: `calc(${roiPos}% - 2px)` }}
      />
    </div>
  )
}

function VerdictCell({
  label,
  value,
  tone,
  big,
}: {
  label: string
  value: string
  tone: string
  big?: boolean
}) {
  return (
    <div className="rounded-sm border border-border/60 bg-surface/50 px-2 py-1.5">
      <div className="text-[9px] uppercase text-dim">{label}</div>
      <div className={`tnum font-semibold ${tone} ${big ? 'text-[15px]' : 'text-[12px]'}`}>
        {value}
      </div>
    </div>
  )
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  prefix = '',
  suffix = '',
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  step: number
  prefix?: string
  suffix?: string
  onChange: (v: number) => void
}) {
  return (
    <label className="mb-2 block">
      <div className="mb-0.5 flex items-center justify-between text-[10px]">
        <span className="uppercase text-dim">{label}</span>
        <span className="tnum font-bold text-foreground">
          {prefix}
          {value.toFixed(step < 1 ? 2 : 0)}
          {suffix}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1 w-full cursor-pointer appearance-none rounded-full bg-surface-2 accent-accent"
        aria-label={label}
      />
    </label>
  )
}