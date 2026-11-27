import { describe, expect, it } from 'vitest'
import { buildBlotterCsv } from '../csv'
import type { ArbitrageOpportunity } from '../types'

describe('buildBlotterCsv', () => {
  it('formats header and escapes embedded quotes in card names', () => {
    const rows: ArbitrageOpportunity[] = [
      {
        uuid: 'uuid-q',
        name: 'Ach! Hans, "Run!"',
        set_code: 'UNH',
        price_date: '2026-09-15',
        finish: 'normal',
        tcg_price: 2.0,
        ck_price: 4.5,
        price_spread: 2.1,
        spread_pct: 65.0,
      },
    ]

    expect(buildBlotterCsv(rows)).toBe(
      [
        'UUID,Name,Set,Finish,TCG_Price,CK_Buylist,Spread_USD,Spread_Pct',
        'uuid-q,"Ach! Hans, ""Run!""",UNH,normal,2,4.5,2.1,65',
      ].join('\n')
    )
  })
})