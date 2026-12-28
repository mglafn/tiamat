'use client'

import { useMemo } from 'react'
import useSWR from 'swr'
import { apiClient } from './api-client'
import type {
  CardMarketSummary,
  CardSearchResult,
  Finish,
  FinishFilter,
  HealthCheck,
  ModelInfoResponse,
  PredictionResponse,
  PriceHistoryPoint,
  SignalItem,
  SignalSort,
} from './types'

const HEALTH_POLL_MS = 30_000

const DEDUPE_MS = {
  lists: 10_000,
  card: 5_000,
} as const

const EMPTY_SIGNALS: SignalItem[] = []

export function useHealth() {
  return useSWR<HealthCheck>('health-status', () => apiClient.getHealth(), {
    refreshInterval: HEALTH_POLL_MS,
    keepPreviousData: true,
  })
}

export function useSignals(finish: FinishFilter, sort: SignalSort = 'spike_prob', minPrice = 1) {
  const { data, error, isLoading, isValidating, mutate } = useSWR<SignalItem[]>(
    ['signals', finish, sort, minPrice],
    () => apiClient.getSignals(finish === 'all' ? undefined : finish, sort, minPrice),
    {
      keepPreviousData: true,
      dedupingInterval: DEDUPE_MS.lists,
    },
  )
  return useMemo(
    () => ({ rows: data ?? EMPTY_SIGNALS, error, isLoading, isValidating, mutate }),
    [data, error, isLoading, isValidating, mutate],
  )
}

export function useModelInfo() {
  return useSWR<ModelInfoResponse>('model-info', () => apiClient.getModelInfo(), {
    dedupingInterval: 30_000,
  })
}

export function useHistory(uuid: string | null, finish: Finish = 'normal', days: number = 60) {
  return useSWR<PriceHistoryPoint[]>(
    uuid ? ['history', uuid, finish, days] : null,
    uuid ? () => apiClient.getHistory(uuid, finish, days) : null,
    { keepPreviousData: false, dedupingInterval: DEDUPE_MS.card },
  )
}

export function useForecast(uuid: string | null, finish: Finish) {
  return useSWR<PredictionResponse>(
    uuid ? ['forecast', uuid, finish] : null,
    uuid ? () => apiClient.getForecast(uuid, finish) : null,
    { keepPreviousData: false, dedupingInterval: DEDUPE_MS.card },
  )
}

export function useSummary(uuid: string | null) {
  return useSWR<CardMarketSummary>(
    uuid ? ['summary', uuid] : null,
    uuid ? () => apiClient.getSummary(uuid) : null,
    { keepPreviousData: false, dedupingInterval: DEDUPE_MS.card },
  )
}

export function useSearch(query: string) {
  const trimmed = query.trim()
  return useSWR<CardSearchResult[]>(
    trimmed.length >= 2 ? ['search', trimmed] : null,
    trimmed.length >= 2 ? () => apiClient.searchCards(trimmed) : null,
  )
}
