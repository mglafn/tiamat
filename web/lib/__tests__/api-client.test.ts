import { describe, expect, it } from 'vitest'
import { ApiError, apiErrorMessage, ApiTimeoutError, buildUrl, errorKind } from '../api-client'

describe('buildUrl', () => {
  it('omits undefined query parameters and encodes values', () => {
    expect(buildUrl('/api/v1/signals', { finish: undefined, limit: 100 })).toBe(
      '/api/v1/signals?limit=100',
    )
    expect(buildUrl('/api/v1/search', { name: 'Ragavan, Nimble', limit: 20 })).toBe(
      '/api/v1/search?name=Ragavan%2C+Nimble&limit=20',
    )
    expect(buildUrl('/api/v1/signals', { min_price: 5, sort: 'current_price' })).toBe(
      '/api/v1/signals?min_price=5&sort=current_price',
    )
  })
})

describe('errorKind and apiErrorMessage', () => {
  it('classifies HTTP, timeout, and network errors and parses FastAPI detail', () => {
    const missing = new ApiError(503, 'Service Unavailable', '{"detail":"Snapshot missing."}')
    expect(missing.detail).toBe('Snapshot missing.')
    expect(apiErrorMessage(missing, 'fallback')).toBe('Snapshot missing.')
    expect(errorKind(new ApiError(404, 'Not Found', 'missing'))).toBe('not-found')
    expect(errorKind(new ApiError(500, 'Server Error', 'boom'))).toBe('server')
    expect(errorKind(new ApiTimeoutError('/x', 6000))).toBe('timeout')
    expect(apiErrorMessage(new ApiTimeoutError('/x', 6000), 'fallback')).toBe('Request timed out.')
    expect(errorKind(new TypeError('Failed to fetch'))).toBe('offline')
    expect(apiErrorMessage(new TypeError('Failed to fetch'), 'fallback')).toBe('fallback')
  })
})
