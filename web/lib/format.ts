/**
 * lib/format.ts
 * -------------
 * Number formatting and presentation helpers for currency, percentages, and identifiers.
 */

import type { PredictionResponse } from './types'

const FIXED2 = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function isNum(n: unknown): n is number {
  return typeof n === 'number' && Number.isFinite(n)
}

export function usd(n: number | null | undefined, opts?: { compact?: boolean }): string {
  if (!isNum(n)) return '—'
  const abs = Math.abs(n)
  if (opts?.compact && Math.round(abs * 100) / 100 >= 1000) {
    return `${n < 0 ? '−' : ''}$${(abs / 1000).toFixed(2)}K`
  }
  const formatted = FIXED2.format(abs)
  const sign = n < 0 && formatted !== '0.00' ? '−' : ''
  return `${sign}$${formatted}`
}

export function pct(n: number | null | undefined, withSign = true): string {
  if (!isNum(n)) return '—'
  const abs = Math.abs(n).toFixed(2)
  const prefix = abs === '0.00' ? '' : n < 0 ? '−' : withSign ? '+' : ''
  return `${prefix}${abs}%`
}

export function shortUuid(uuid: string | null | undefined): string {
  if (!uuid) return '—'
  return `${uuid.slice(0, 4)}-${uuid.slice(-4)}`
}

export function displayName(row: { uuid: string; name?: string | null }): string {
  return row.name && row.name !== row.uuid ? row.name : shortUuid(row.uuid)
}

export function returnTone(value: number): string {
  if (value === 0) return 'text-muted-foreground'
  return value > 0 ? 'text-up' : 'text-down'
}

export function pairKey(row: { uuid: string; finish: string }): string {
  return `${row.uuid}:${row.finish}`
}

export function isActiveSignal(
  forecast: Pick<PredictionResponse, 'spike_prob' | 'spike_prob_threshold'>,
): boolean {
  return forecast.spike_prob >= forecast.spike_prob_threshold
}
