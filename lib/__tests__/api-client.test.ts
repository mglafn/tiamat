import { describe, expect, it } from 'vitest'
import { ApiError, buildUrl, errorKind } from '../api-client'
import { displayName } from '../format'

describe('buildUrl', () => {
  it('omits undefined query parameters and encodes values', () => {
    expect(buildUrl('/api/v1/arbitrage', { min_spread: 0, finish: undefined, limit: 100 })).toBe(
      '/api/v1/arbitrage?min_spread=0&limit=100'
    )
    expect(buildUrl('/api/v1/search', { name: 'Ragavan, Nimble', limit: 20 })).toBe(
      '/api/v1/search?name=Ragavan%2C+Nimble&limit=20'
    )
  })
})

describe('errorKind', () => {
  it('classifies HTTP, timeout, and network errors', () => {
    expect(errorKind(new ApiError(404, 'Not Found', 'missing'))).toBe('not-found')
    expect(errorKind(new ApiError(500, 'Server Error', 'boom'))).toBe('server')
    expect(errorKind(new Error("Request to '/x' timed out after 6000ms"))).toBe('timeout')
    expect(errorKind(new TypeError('Failed to fetch'))).toBe('offline')
  })
})

describe('displayName', () => {
  it('falls back to shortUuid when name is missing or equals uuid', () => {
    expect(displayName({ uuid: '12345678-abcd-efgh', name: 'Black Lotus' })).toBe('Black Lotus')
    expect(displayName({ uuid: '12345678-abcd-efgh', name: '12345678-abcd-efgh' })).toBe(
      '1234-efgh'
    )
  })
})