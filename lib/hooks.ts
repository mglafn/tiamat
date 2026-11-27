'use client'

import { useMemo } from 'react'
import useSWR from 'swr'
import { apiClient, type HealthPayload } from './api-client'
import type {
  ArbitrageOpportunity,
  CardMarketSummary,
  CardSearchResult,
  CardVariant,
  PredictionResponse,
  PriceHistoryPoint,
} from './types'

export type { HealthPayload }
export type EngineState = 'checking' | 'online' | 'degraded' | 'offline'

export interface EngineStatus {
  state: EngineState
  isLoading: boolean
  dbConnected: boolean | null
  modelLoaded: boolean | null
  isOffline: boolean
}

const POLL_MS = {
  health: 10_000,
  arbitrage: 20_000,
} as const

const DEDUPE_MS = {
  arbitrage: 10_000,
  card: 5_000,
} as const

const EMPTY_ARBITRAGE: ArbitrageOpportunity[] = []
Object.freeze(EMPTY_ARBITRAGE)

const EMPTY_PRINTINGS: CardVariant[] = []
Object.freeze(EMPTY_PRINTINGS)

export function useHealth() {
  return useSWR<HealthPayload>('health-status', () => apiClient.getHealth(), {
    refreshInterval: POLL_MS.health,
    keepPreviousData: true,
  })
}

export function useEngineStatus(): EngineStatus {
  const { data: health, isLoading } = useHealth()

  return useMemo(() => {
    if (!health) {
      return {
        state: 'checking',
        isLoading,
        dbConnected: null,
        modelLoaded: null,
        isOffline: true,
      }
    }
    if (health.source === 'offline') {
      return {
        state: 'offline',
        isLoading,
        dbConnected: false,
        modelLoaded: false,
        isOffline: true,
      }
    }
    const state: EngineState = health.status === 'healthy' ? 'online' : 'degraded'
    return {
      state,
      isLoading,
      dbConnected: health.db_connected,
      modelLoaded: health.model_loaded,
      isOffline: false,
    }
  }, [health, isLoading])
}

export function useArbitrage(minSpread: number, finish: string) {
  const { data, error, isLoading, isValidating, mutate } = useSWR<ArbitrageOpportunity[]>(
    ['arbitrage-book', minSpread, finish],
    () => apiClient.getArbitrage(minSpread, finish),
    {
      refreshInterval: POLL_MS.arbitrage,
      keepPreviousData: true,
      dedupingInterval: DEDUPE_MS.arbitrage,
    }
  )

  return useMemo(
    () => ({
      rows: data ?? EMPTY_ARBITRAGE,
      error,
      isLoading,
      isValidating,
      mutate,
    }),
    [data, error, isLoading, isValidating, mutate]
  )
}

export function useHistory(uuid: string | null, finish: string = 'normal', days: number = 60) {
  return useSWR<PriceHistoryPoint[]>(
    uuid ? ['history', uuid, finish, days] : null,
    uuid ? () => apiClient.getHistory(uuid, finish, days) : null,
    {
      keepPreviousData: true,
      dedupingInterval: DEDUPE_MS.card,
    }
  )
}

export function useForecast(uuid: string | null, finish: string) {
  return useSWR<PredictionResponse | null>(
    uuid ? ['forecast', uuid, finish] : null,
    uuid ? () => apiClient.getForecast(uuid, finish) : null,
    {
      // Prevent flashing prior card's forecast under newly selected card title
      keepPreviousData: false,
      dedupingInterval: DEDUPE_MS.card,
    }
  )
}

export function useSummary(uuid: string | null) {
  return useSWR<CardMarketSummary | null>(
    uuid ? ['summary', uuid] : null,
    uuid ? () => apiClient.getSummary(uuid) : null,
    {
      // Prevent flashing prior card's metadata under newly selected card title
      keepPreviousData: false,
      dedupingInterval: DEDUPE_MS.card,
    }
  )
}

export function usePrintings(uuid: string | null) {
  const { data, error, isLoading } = useSWR<CardVariant[]>(
    uuid ? ['printings', uuid] : null,
    uuid ? () => apiClient.getPrintings(uuid) : null,
    {
      keepPreviousData: true,
    }
  )

  return useMemo(
    () => ({
      printings: data ?? EMPTY_PRINTINGS,
      error,
      isLoading,
    }),
    [data, error, isLoading]
  )
}

export function useSearch(query: string) {
  const trimmed = query.trim()
  return useSWR<CardSearchResult[]>(
    trimmed.length >= 2 ? ['search', trimmed] : null,
    trimmed.length >= 2 ? () => apiClient.searchCards(trimmed) : null,
    {
      keepPreviousData: true,
    }
  )
}