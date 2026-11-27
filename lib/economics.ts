/**
 * lib/economics.ts
 * -----------------
 * Unit-economics decomposition engine with exact TCGplayer Direct fee modeling.
 */

import { FEE_CONSTANTS } from './constants'
import type { ArbitrageOpportunity } from './types'

export type LandedChannel = 'direct' | 'spatial_ck' | 'buyer'

export interface EconInputs {
  /** Projected or target exit sale price in USD. */
  exitPrice: number
  /** Current acquisition retail price in USD. */
  acqPrice: number
  /** Whether TCGplayer Pro seller fee (+2.5%) applies. */
  pro: boolean
  /** Sales tax rate as a decimal fraction (e.g. 0.075 for 7.5%). */
  taxRate: number
  /** Outbound shipping/handling cost per unit in USD. */
  freightPerUnit: number
  /** Condition realization factor kappa in (0, 1] (e.g. 0.985 for 98.5%). */
  kappa: number
  /** Target minimum ROI threshold as a percentage (e.g. 8 for 8%). */
  hurdlePct: number
}

export interface WaterfallStep {
  key: string
  label: string
  delta: number
  balance: number
  kind: 'start' | 'fee' | 'cost' | 'risk' | 'result'
  note?: string
}

export interface DirectPayoutBreakdown {
  regime: 'ineligible' | 'tier1' | 'tier2'
  exitPrice: number
  effectiveExit: number
  commission: number
  proFee: number
  processing: number
  fixedFee: number
  /** Unrounded sum of fee components (used for feeLoadPct parity). */
  platformFees: number
  afterPlatform: number
  afterFreight: number
  haircut: number
  finalBalance: number
  netPayout: number
}

export interface EconResult {
  steps: WaterfallStep[]
  exitPrice: number
  netPayout: number
  landedBasis: number
  landedSteps: WaterfallStep[]
  netProfit: number
  netRoiPct: number
  grossMarginPct: number
  clearsHurdle: boolean
  breakevenExit: number
  feeLoadPct: number
}

export function roundHalfEven(n: number, decimals = 2): number {
  const factor = 10 ** decimals
  const scaled = Number((n * factor).toFixed(6))
  const floored = Math.floor(scaled)
  const frac = scaled - floored
  if (Math.abs(frac - 0.5) < 1e-6) {
    return (floored % 2 === 0 ? floored : floored + 1) / factor
  }
  return Math.round(scaled) / factor
}

function fmt(n: number): string {
  return `$${n.toFixed(2)}`
}

export function directDeadZoneMax(pro: boolean): number {
  return pro ? FEE_CONSTANTS.DIRECT_DEAD_ZONE_MAX_PRO : FEE_CONSTANTS.DIRECT_DEAD_ZONE_MAX
}

export function effectiveDirectExit(exitPrice: number, pro: boolean): number {
  const deadZoneMax = directDeadZoneMax(pro)
  return exitPrice >= FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN && exitPrice <= deadZoneMax
    ? FEE_CONSTANTS.DIRECT_TIER1_MAX_USD
    : exitPrice
}

export function inboundPostage(acqPrice: number): number {
  return acqPrice < FEE_CONSTANTS.INBOUND_POSTAGE_THRESHOLD_USD
    ? FEE_CONSTANTS.INBOUND_POSTAGE_LOW_USD
    : FEE_CONSTANTS.INBOUND_POSTAGE_HIGH_USD
}

export function computeLandedBasisAmount(
  acqPrice: number,
  taxRate: number = FEE_CONSTANTS.DEFAULT_TAX_RATE,
  channel: LandedChannel = 'direct'
): number {
  const channelFreight =
    channel === 'direct'
      ? FEE_CONSTANTS.HUB_FREIGHT_USD
      : channel === 'spatial_ck'
        ? FEE_CONSTANTS.OUTBOUND_BATCH_FREIGHT_USD
        : 0
  return acqPrice * (1 + taxRate) + inboundPostage(acqPrice) + channelFreight
}

export function computeStagedTotals(rows: ArbitrageOpportunity[]): {
  stagedBasis: number
  stagedExpectedPayout: number
  blendedROI: number
} {
  const stagedBasis = rows.reduce((acc, r) => {
    const ask = r.tcg_price || 0
    if (ask <= 0) return acc
    return acc + computeLandedBasisAmount(ask, FEE_CONSTANTS.DEFAULT_TAX_RATE, 'spatial_ck')
  }, 0)

  const stagedExpectedPayout = rows.reduce(
    (acc, r) => acc + (r.ck_price || 0) * FEE_CONSTANTS.STORE_CREDIT_MULTIPLIER,
    0
  )

  const blendedROI =
    stagedBasis > 0 ? ((stagedExpectedPayout - stagedBasis) / stagedBasis) * 100 : 0

  return { stagedBasis, stagedExpectedPayout, blendedROI }
}

export function computeDirectPayoutBreakdown(inp: EconInputs): DirectPayoutBreakdown {
  const { exitPrice, pro, taxRate, freightPerUnit, kappa } = inp

  if (exitPrice < FEE_CONSTANTS.DIRECT_FLOOR_USD) {
    return {
      regime: 'ineligible',
      exitPrice,
      effectiveExit: exitPrice,
      commission: 0,
      proFee: 0,
      processing: 0,
      fixedFee: 0,
      // Preserves 100% feeLoadPct on ineligible sub-$0.40 exits until Phase C
      platformFees: exitPrice,
      afterPlatform: 0,
      afterFreight: 0,
      haircut: 0,
      finalBalance: 0,
      netPayout: 0,
    }
  }

  const effectiveExit = effectiveDirectExit(exitPrice, pro)
  let regime: DirectPayoutBreakdown['regime']
  let commission = 0
  let proFee = 0
  let processing = 0
  let fixedFee = 0
  let platformFees = 0
  let afterPlatform = 0

  if (effectiveExit < FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN) {
    regime = 'tier1'
    commission = roundHalfEven(effectiveExit * FEE_CONSTANTS.DIRECT_TIER1_RATE)
    platformFees = commission
    afterPlatform = Math.max(0, roundHalfEven(effectiveExit - commission))
  } else {
    regime = 'tier2'
    commission = Math.min(
      effectiveExit * FEE_CONSTANTS.DIRECT_COMMISSION,
      FEE_CONSTANTS.COMMISSION_CAP_USD
    )
    proFee = pro
      ? Math.min(effectiveExit * FEE_CONSTANTS.PRO_FEE, FEE_CONSTANTS.COMMISSION_CAP_USD)
      : 0
    // PLACEHOLDER (HQ-06): Gross tax multiplier included in Direct processing base
    processing = effectiveExit * (1 + taxRate) * FEE_CONSTANTS.PROCESSING_RATE
    fixedFee = FEE_CONSTANTS.DIRECT_FIXED_USD
    platformFees = commission + proFee + processing + fixedFee
    // Parity reset: synchronize balance with fees.py rounded total-fee deduction
    const platformFeesRounded = roundHalfEven(platformFees)
    afterPlatform = Math.max(0, roundHalfEven(effectiveExit - platformFeesRounded))
  }

  const afterFreight = afterPlatform - freightPerUnit
  const haircut = afterFreight * (1 - kappa)
  const finalBalance = afterFreight - haircut

  return {
    regime,
    exitPrice,
    effectiveExit,
    commission,
    proFee,
    processing,
    fixedFee,
    platformFees,
    afterPlatform,
    afterFreight,
    haircut,
    finalBalance,
    netPayout: Math.max(0, roundHalfEven(finalBalance)),
  }
}

export function toExitWaterfallSteps(b: DirectPayoutBreakdown, inp: EconInputs): WaterfallStep[] {
  if (b.regime === 'ineligible') {
    return [
      {
        key: 'gross',
        label: 'Projected Exit',
        delta: b.exitPrice,
        balance: b.exitPrice,
        kind: 'start',
      },
      {
        key: 'floor',
        label: `Below Direct Floor (<${fmt(FEE_CONSTANTS.DIRECT_FLOOR_USD)})`,
        delta: -b.exitPrice,
        balance: 0,
        kind: 'fee',
        note: 'ineligible',
      },
      { key: 'net', label: 'Net Payout', delta: 0, balance: 0, kind: 'result' },
    ]
  }

  const steps: WaterfallStep[] = [
    {
      key: 'gross',
      label:
        b.effectiveExit !== b.exitPrice
          ? `Clamped Exit (${fmt(FEE_CONSTANTS.DIRECT_TIER1_MAX_USD)})`
          : 'Projected Exit',
      delta: b.effectiveExit,
      balance: b.effectiveExit,
      kind: 'start',
    },
  ]

  if (b.regime === 'tier1') {
    steps.push({
      key: 'commission',
      label: `Direct Fee (<${fmt(FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN)} Flat ${Math.round(FEE_CONSTANTS.DIRECT_TIER1_RATE * 100)}%)`,
      delta: -b.commission,
      balance: b.afterPlatform,
      kind: 'fee',
      note: '50% flat fee (commission waived)',
    })
  } else {
    let bal = b.effectiveExit - b.commission
    steps.push({
      key: 'commission',
      label: 'Direct Commission',
      delta: -b.commission,
      balance: bal,
      kind: 'fee',
      note: `${(FEE_CONSTANTS.DIRECT_COMMISSION * 100).toFixed(2)}% × ${fmt(b.effectiveExit)}`,
    })

    if (inp.pro) {
      bal -= b.proFee
      steps.push({
        key: 'pro',
        label: 'TCGplayer Pro Fee',
        delta: -b.proFee,
        balance: bal,
        kind: 'fee',
        note: `${(FEE_CONSTANTS.PRO_FEE * 100).toFixed(2)}% × ${fmt(b.effectiveExit)}`,
      })
    }

    bal -= b.processing
    steps.push({
      key: 'processing',
      label: 'Payment Processing',
      delta: -b.processing,
      balance: bal,
      kind: 'fee',
      note: `${(FEE_CONSTANTS.PROCESSING_RATE * 100).toFixed(1)}% × gross`,
    })

    steps.push({
      key: 'order',
      label: 'Direct Fixed Fee',
      delta: -b.fixedFee,
      balance: b.afterPlatform,
      kind: 'fee',
      note: `${fmt(b.fixedFee)} / unit`,
    })
  }

  steps.push({
    key: 'freight',
    label: 'Outbound Freight',
    delta: -inp.freightPerUnit,
    balance: b.afterFreight,
    kind: 'cost',
    note: 'amortized batch',
  })

  steps.push({
    key: 'kappa',
    label: 'Condition Haircut (κ)',
    delta: -b.haircut,
    balance: b.finalBalance,
    kind: 'risk',
    note: `κ = ${(inp.kappa * 100).toFixed(1)}%`,
  })

  steps.push({ key: 'net', label: 'Net Payout', delta: 0, balance: b.finalBalance, kind: 'result' })
  return steps
}

export function computeExitWaterfall(inp: EconInputs): { steps: WaterfallStep[]; netPayout: number } {
  const breakdown = computeDirectPayoutBreakdown(inp)
  return {
    steps: toExitWaterfallSteps(breakdown, inp),
    netPayout: breakdown.netPayout,
  }
}

export function computeLandedBasis(inp: EconInputs): { steps: WaterfallStep[]; landedBasis: number } {
  const { acqPrice, taxRate } = inp
  const steps: WaterfallStep[] = []
  let bal = acqPrice

  steps.push({ key: 'acq', label: 'Acquisition Close', delta: acqPrice, balance: bal, kind: 'start' })

  const tax = acqPrice * taxRate
  bal += tax
  steps.push({
    key: 'tax',
    label: 'Sales Tax',
    delta: tax,
    balance: bal,
    kind: 'cost',
    note: `${(taxRate * 100).toFixed(1)}%`,
  })

  const inbound = inboundPostage(acqPrice)
  bal += inbound
  steps.push({
    key: 'inbound',
    label: 'Inbound Postage',
    delta: inbound,
    balance: bal,
    kind: 'cost',
    note:
      acqPrice < FEE_CONSTANTS.INBOUND_POSTAGE_THRESHOLD_USD
        ? `<$${FEE_CONSTANTS.INBOUND_POSTAGE_THRESHOLD_USD} tier`
        : `≥$${FEE_CONSTANTS.INBOUND_POSTAGE_THRESHOLD_USD} tier`,
  })

  bal += FEE_CONSTANTS.HUB_FREIGHT_USD
  steps.push({
    key: 'hub',
    label: 'Hub Freight',
    delta: FEE_CONSTANTS.HUB_FREIGHT_USD,
    balance: bal,
    kind: 'cost',
    note: 'bulk freight',
  })

  steps.push({ key: 'landed', label: 'Landed Basis', delta: 0, balance: bal, kind: 'result' })
  return { steps, landedBasis: roundHalfEven(bal) }
}

/**
 * Solve the minimum exit price that recovers `landedBasis`.
 * Expects kappa in (0, 1]; non-positive kappa falls back to 1.0 to avoid division by zero.
 */
export function solveBreakevenExit(landedBasis: number, inp: EconInputs): number {
  const safeKappa = inp.kappa > 0 ? inp.kappa : 1
  const requiredPreKappa = landedBasis / safeKappa + inp.freightPerUnit
  const tier1Breakeven = requiredPreKappa / (1 - FEE_CONSTANTS.DIRECT_TIER1_RATE)
  if (tier1Breakeven < FEE_CONSTANTS.DIRECT_DEAD_ZONE_MIN) {
    return roundHalfEven(tier1Breakeven)
  }

  const proRate = inp.pro ? FEE_CONSTANTS.PRO_FEE : 0
  const processingRate = (1 + inp.taxRate) * FEE_CONSTANTS.PROCESSING_RATE
  const tier2Denom = 1 - FEE_CONSTANTS.DIRECT_COMMISSION - proRate - processingRate
  const tier2Uncapped =
    tier2Denom > 0 ? (requiredPreKappa + FEE_CONSTANTS.DIRECT_FIXED_USD) / tier2Denom : 0

  const commissionCapTrigger = FEE_CONSTANTS.COMMISSION_CAP_USD / FEE_CONSTANTS.DIRECT_COMMISSION
  if (tier2Uncapped <= commissionCapTrigger) {
    return roundHalfEven(tier2Uncapped)
  }

  const cappedDirectDenom = 1 - proRate - processingRate
  const cappedDirect =
    cappedDirectDenom > 0
      ? (requiredPreKappa + FEE_CONSTANTS.DIRECT_FIXED_USD + FEE_CONSTANTS.COMMISSION_CAP_USD) /
        cappedDirectDenom
      : 0
  const proCapTrigger = FEE_CONSTANTS.COMMISSION_CAP_USD / FEE_CONSTANTS.PRO_FEE
  if (inp.pro && cappedDirect > proCapTrigger) {
    const bothCappedDenom = 1 - processingRate
    const bothCapped =
      bothCappedDenom > 0
        ? (requiredPreKappa +
            FEE_CONSTANTS.DIRECT_FIXED_USD +
            2 * FEE_CONSTANTS.COMMISSION_CAP_USD) /
          bothCappedDenom
        : 0
    return roundHalfEven(bothCapped)
  }

  return roundHalfEven(cappedDirect)
}

export function runEconomics(inp: EconInputs): EconResult {
  const breakdown = computeDirectPayoutBreakdown(inp)
  const steps = toExitWaterfallSteps(breakdown, inp)
  const { netPayout, effectiveExit, platformFees } = breakdown
  const { steps: landedSteps, landedBasis } = computeLandedBasis(inp)

  const netProfit = roundHalfEven(netPayout - landedBasis)
  const netRoiPct = landedBasis > 0 ? roundHalfEven((netProfit / landedBasis) * 100) : 0
  const grossMarginPct = netPayout > 0 ? roundHalfEven((netProfit / netPayout) * 100) : 0
  const feeLoadPct = effectiveExit > 0 ? roundHalfEven((platformFees / effectiveExit) * 100) : 0
  const breakevenExit = solveBreakevenExit(landedBasis, inp)

  return {
    steps,
    landedSteps,
    exitPrice: roundHalfEven(inp.exitPrice),
    netPayout,
    landedBasis,
    netProfit,
    netRoiPct,
    grossMarginPct,
    clearsHurdle: netRoiPct >= inp.hurdlePct,
    breakevenExit,
    feeLoadPct,
  }
}