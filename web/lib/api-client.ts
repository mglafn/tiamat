import type {
  CardMarketSummary,
  CardSearchResult,
  Finish,
  HealthCheck,
  ModelInfoResponse,
  PredictionResponse,
  PriceHistoryPoint,
  SignalItem,
  SignalSort,
} from './types'

const REQUEST_TIMEOUT_MS = 6000
export const SIGNAL_LIST_LIMIT = 100

type ApiErrorKind = 'not-found' | 'timeout' | 'offline' | 'server'

function parseErrorDetail(body: string): string {
  try {
    const parsed = JSON.parse(body) as { detail?: unknown }
    if (typeof parsed.detail === 'string' && parsed.detail.trim().length > 0) {
      return parsed.detail.trim()
    }
  } catch {
    // Non-JSON error body; keep empty detail.
  }
  return ''
}

export class ApiError extends Error {
  public detail: string

  constructor(
    public status: number,
    public statusText: string,
    public body: string,
  ) {
    super(`API Error ${status} (${statusText}): ${body}`)
    this.name = 'ApiError'
    this.detail = parseErrorDetail(body)
  }
}

export class ApiTimeoutError extends Error {
  constructor(url: string, timeoutMs: number) {
    super(`Request to '${url}' timed out after ${timeoutMs}ms`)
    this.name = 'ApiTimeoutError'
  }
}

export function errorKind(err: unknown): ApiErrorKind {
  if (err instanceof ApiError) {
    return err.status === 404 ? 'not-found' : 'server'
  }
  if (err instanceof ApiTimeoutError) {
    return 'timeout'
  }
  return 'offline'
}

export function apiErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.detail || fallback
  }
  if (err instanceof ApiTimeoutError) {
    return 'Request timed out.'
  }
  return fallback
}

export function buildUrl(
  path: string,
  params?: Record<string, string | number | undefined>,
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
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) })
    if (!res.ok) {
      const errorBody = await res.text().catch(() => 'Unknown error')
      throw new ApiError(res.status, res.statusText, errorBody)
    }
    return (await res.json()) as T
  } catch (err: unknown) {
    if (err instanceof DOMException && (err.name === 'TimeoutError' || err.name === 'AbortError')) {
      throw new ApiTimeoutError(url, REQUEST_TIMEOUT_MS)
    }
    throw err
  }
}

export const apiClient = {
  getHealth: async (): Promise<HealthCheck> => {
    try {
      return await apiFetch<HealthCheck>('/health')
    } catch {
      return {
        status: 'offline',
        db_connected: false,
        model_loaded: false,
        snapshot_date: null,
        snapshot_stale: false,
      }
    }
  },
  getSignals: (
    finish?: Finish,
    sort: SignalSort = 'spike_prob',
    minPrice = 1,
    limit = SIGNAL_LIST_LIMIT,
  ) =>
    apiFetch<SignalItem[]>(
      buildUrl('/api/v1/signals', { finish, sort, min_price: minPrice, limit }),
    ),
  getModelInfo: () => apiFetch<ModelInfoResponse>('/api/v1/model'),
  getHistory: (uuid: string, finish = 'normal', days = 60) =>
    apiFetch<PriceHistoryPoint[]>(
      buildUrl(`/api/v1/card/history/${encodeURIComponent(uuid)}`, { finish, days }),
    ),
  getForecast: (uuid: string, finish = 'normal') =>
    apiFetch<PredictionResponse>(
      buildUrl(`/api/v1/forecast/${encodeURIComponent(uuid)}`, { finish }),
    ),
  getSummary: (uuid: string) =>
    apiFetch<CardMarketSummary>(`/api/v1/card/summary/${encodeURIComponent(uuid)}`),
  searchCards: (query: string, limit = 20) =>
    apiFetch<CardSearchResult[]>(buildUrl('/api/v1/search', { name: query, limit })),
}
