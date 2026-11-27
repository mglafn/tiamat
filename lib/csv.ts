import type { ArbitrageOpportunity } from './types'

const BLOTTER_HEADERS = [
  'UUID',
  'Name',
  'Set',
  'Finish',
  'TCG_Price',
  'CK_Buylist',
  'Spread_USD',
  'Spread_Pct',
] as const

export function buildBlotterCsv(rows: readonly ArbitrageOpportunity[]): string {
  const csvLines = rows.map((r) =>
    [
      r.uuid,
      `"${(r.name || 'Unknown').replace(/"/g, '""')}"`,
      r.set_code || 'OTC',
      r.finish,
      r.tcg_price,
      r.ck_price,
      r.price_spread,
      r.spread_pct,
    ].join(',')
  )
  return [BLOTTER_HEADERS.join(','), ...csvLines].join('\n')
}

export function exportBlotterCsv(rows: readonly ArbitrageOpportunity[], now = new Date()): void {
  if (rows.length === 0) return
  const blob = new Blob([buildBlotterCsv(rows)], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `execution_blotter_${now.toISOString().split('T')[0]}.csv`
  link.click()
  URL.revokeObjectURL(url)
}