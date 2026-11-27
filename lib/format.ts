/**
 * lib/format.ts
 * -------------
 * Number formatting and presentation helpers for currency, percentages, and identifiers.
 */

const FIXED2 = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function isNum(n: unknown): n is number {
  return typeof n === 'number' && Number.isFinite(n)
}

export function usd(
  n: number | null | undefined,
  opts?: { compact?: boolean; fallback?: string }
): string {
  if (!isNum(n)) {
    return opts?.fallback ?? '—'
  }
  if (opts?.compact && Math.abs(n) >= 1000) {
    return `$${(n / 1000).toFixed(2)}K`
  }
  return `$${FIXED2.format(n)}`
}

export function pct(
  n: number | null | undefined,
  withSign = true,
  opts?: { fallback?: string }
): string {
  if (!isNum(n)) {
    return opts?.fallback ?? '—'
  }
  const prefix = withSign && n > 0 ? '+' : ''
  return `${prefix}${n.toFixed(2)}%`
}

export function shortUuid(uuid: string | null | undefined): string {
  if (!uuid) return '—'
  return `${uuid.slice(0, 4)}-${uuid.slice(-4)}`
}

export function displayName(row: { uuid: string; name?: string | null }): string {
  return row.name && row.name !== row.uuid ? row.name : shortUuid(row.uuid)
}

/** Signed currency with explicit +/- prefix, for waterfall deltas. */
export function signedUsd(n: number | null | undefined): string {
  if (!isNum(n)) return '—'
  const sign = n > 0 ? '+' : n < 0 ? '−' : ''
  return `${sign}$${FIXED2.format(Math.abs(n))}`
}