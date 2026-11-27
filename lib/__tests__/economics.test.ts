import { describe, expect, it } from 'vitest'
import {
  computeExitWaterfall,
  computeLandedBasis,
  computeLandedBasisAmount,
  computeStagedTotals,
  roundHalfEven,
  runEconomics,
  type EconInputs,
} from '../economics'

function makeInputs(overrides: Partial<EconInputs> = {}): EconInputs {
  return {
    exitPrice: 15.0,
    acqPrice: 10.0,
    pro: false,
    taxRate: 0.075,
    freightPerUnit: 0,
    kappa: 1.0,
    hurdlePct: 8,
    ...overrides,
  }
}

describe('roundHalfEven', () => {
  it('uses IEEE 754 Banker rounding on exact halves', () => {
    expect(roundHalfEven(1.245)).toBe(1.24)
    expect(roundHalfEven(1.255)).toBe(1.26)
    expect(roundHalfEven(2.495)).toBe(2.5)
  })
})

const DIRECT_PAYOUT_CASES: Array<{ exitPrice: number; pro: boolean; expected: number }> = [
  { exitPrice: 0.39, pro: false, expected: 0.0 },
  { exitPrice: 0.4, pro: false, expected: 0.2 },
  { exitPrice: 2.49, pro: false, expected: 1.25 },
  { exitPrice: 2.5, pro: false, expected: 1.25 },
  { exitPrice: 2.67, pro: false, expected: 1.25 },
  { exitPrice: 2.68, pro: false, expected: 1.25 },
  { exitPrice: 2.68, pro: true, expected: 1.25 },
  { exitPrice: 2.75, pro: true, expected: 1.25 },
  { exitPrice: 2.76, pro: true, expected: 1.25 },
  { exitPrice: 5.0, pro: false, expected: 3.3 },
  { exitPrice: 5.0, pro: true, expected: 3.17 },
  { exitPrice: 100.0, pro: false, expected: 87.24 },
  { exitPrice: 100.0, pro: true, expected: 84.74 },
  { exitPrice: 1000.0, pro: false, expected: 897.0 },
  { exitPrice: 1000.0, pro: true, expected: 872.0 },
]

describe('computeExitWaterfall parity with Python fees.py', () => {
  for (const { exitPrice, pro, expected } of DIRECT_PAYOUT_CASES) {
    it(`matches Direct payout schedule for exit=${exitPrice} pro=${pro}`, () => {
      const { steps, netPayout } = computeExitWaterfall(makeInputs({ exitPrice, pro, kappa: 1.0 }))
      expect(netPayout).toBe(expected)
      const lastStep = steps[steps.length - 1]
      if (lastStep && lastStep.balance >= 0) {
        expect(roundHalfEven(lastStep.balance)).toBe(netPayout)
      }
    })
  }

  it('characterizes negative final step balance when freight exceeds net proceeds', () => {
    const { steps, netPayout } = computeExitWaterfall(
      makeInputs({ exitPrice: 0.6, freightPerUnit: 0.5, kappa: 0.985 })
    )
    expect(netPayout).toBe(0)
    expect(steps.at(-1)!.balance).toBeLessThan(0)
  })
})

describe('computeLandedBasisAmount parity across channels', () => {
  it('applies inbound postage tier and channel freight', () => {
    expect(computeLandedBasisAmount(4.99, 0.075, 'direct')).toBeCloseTo(6.36625, 6)
    expect(computeLandedBasisAmount(5.0, 0.075, 'direct')).toBeCloseTo(5.537, 6)
    expect(computeLandedBasisAmount(10.0, 0.075, 'spatial_ck')).toBeCloseTo(10.99, 6)
    expect(computeLandedBasisAmount(10.0, 0.075, 'buyer')).toBeCloseTo(10.9, 6)
    expect(computeLandedBasis(makeInputs({ acqPrice: 10.0 })).landedBasis).toBe(10.91)
  })
})

describe('runEconomics and computeStagedTotals', () => {
  it('computes net payout, landed basis, breakeven, and hurdle verdict', () => {
    const res = runEconomics(makeInputs({ exitPrice: 15.0, acqPrice: 10.0, kappa: 0.985 }))
    expect(res.netPayout).toBe(11.95)
    expect(res.landedBasis).toBe(10.91)
    expect(res.netProfit).toBe(1.04)
    expect(res.netRoiPct).toBe(9.53)
    expect(res.clearsHurdle).toBe(true)
    expect(res.breakevenExit).toBe(13.8)
  })

  it('characterizes 100% feeLoadPct on ineligible sub-$0.40 exit', () => {
    const res = runEconomics(makeInputs({ exitPrice: 0.3, acqPrice: 0.1 }))
    expect(res.netPayout).toBe(0)
    expect(res.feeLoadPct).toBe(100)
  })

  it('computes staged blotter totals for empty and populated selections', () => {
    expect(computeStagedTotals([])).toEqual({
      stagedBasis: 0,
      stagedExpectedPayout: 0,
      blendedROI: 0,
    })

    const staged = computeStagedTotals([
      {
        uuid: 'uuid-a',
        name: 'Alpha Winner',
        set_code: 'TST',
        price_date: '2026-09-15',
        finish: 'normal',
        tcg_price: 10.0,
        ck_price: 15.0,
        price_spread: 8.51,
        spread_pct: 77.43,
      },
    ])
    expect(staged.stagedBasis).toBeCloseTo(10.99, 6)
    expect(staged.stagedExpectedPayout).toBeCloseTo(19.5, 6)
    expect(staged.blendedROI).toBeCloseTo(77.434031, 4)
  })
})