import type {
  ArbitrageOpportunity,
  CardMarketSummary,
  CardSearchResult,
  CardVariant,
  HealthCheck,
  PredictionResponse,
  PriceHistoryPoint,
} from './types'

const REQUEST_TIMEOUT_MS = 6000

export type ApiErrorKind = 'not-found' | 'timeout' | 'offline' | 'server'
export type HealthPayload = HealthCheck & { source: 'live' | 'offline' }

export class ApiError extends Error {
  constructor(
    public status: number,
    public statusText: string,
    public body: string
  ) {
    super(`API Error ${status} (${statusText}): ${body}`)
    this.name = 'ApiError'
  }
}

export function errorKind(err: unknown): ApiErrorKind {
  if (err instanceof ApiError) {
    return err.status === 404 ? 'not-found' : 'server'
  }
  if (err instanceof Error && err.message.includes('timed out')) {
    return 'timeout'
  }
  return 'offline'
}

export function buildUrl(
  path: string,
  params?: Record<string, string | number | undefined>
): string {
  if (!params) return path
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) {
      search.set(key, String(value))
    }
  }
  const qs = search.toString()
  return qs ? `${path}?${qs}` : path
}

async function apiFetch<T>(url: string): Promise<T> {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  try {
    const res = await fetch(url, { signal: controller.signal })
    if (!res.ok) {
      const errorBody = await res.text().catch(() => 'Unknown error')
      throw new ApiError(res.status, res.statusText, errorBody)
    }
    return (await res.json()) as T
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error(`Request to '${url}' timed out after ${REQUEST_TIMEOUT_MS}ms`)
    }
    throw err
  } finally {
    clearTimeout(timeoutId)
  }
}

export const apiClient = {
  getHealth: async (): Promise<HealthPayload> => {
    try {
      const data = await apiFetch<HealthCheck>('/health')
      return { ...data, source: 'live' }
    } catch {
      return { status: 'offline', db_connected: false, model_loaded: false, source: 'offline' }
    }
  },
  getArbitrage: (minSpread: number, finish?: string, limit = 100) =>
    apiFetch<ArbitrageOpportunity[]>(
      buildUrl('/api/v1/arbitrage', {
        min_spread: minSpread,
        finish: finish && finish !== 'all' ? finish : undefined,
        limit,
      })
    ),
  getHistory: (uuid: string, finish = 'normal', days = 60) =>
    apiFetch<PriceHistoryPoint[]>(
      buildUrl(`/api/v1/card/history/${encodeURIComponent(uuid)}`, { finish, days })
    ),
  getForecast: (uuid: string, finish = 'normal') =>
    apiFetch<PredictionResponse>(
      buildUrl(`/api/v1/forecast/${encodeURIComponent(uuid)}`, { finish })
    ),
  getSummary: (uuid: string) =>
    apiFetch<CardMarketSummary>(`/api/v1/card/summary/${encodeURIComponent(uuid)}`),
  getPrintings: (uuid: string) =>
    apiFetch<CardVariant[]>(`/api/v1/card/printings/${encodeURIComponent(uuid)}`),
  searchCards: (query: string, limit = 20) =>
    apiFetch<CardSearchResult[]>(buildUrl('/api/v1/search', { name: query, limit })),
}