import { describe, it, expect } from 'vitest'
import { videoRetryDecision } from './video-retry'

describe('video retry decision', () => {
  it('retries recoverable errors with backoff and only gives up for missing recordings', () => {
    const url = '/static/recordings/c/l/hls/en.m3u8'
    expect([0, 1, 2, 3, 4, 5].map((n) => videoRetryDecision(url, 2, null, n))).toEqual(
      [1000, 2000, 4000, 8000, 15000, 15000].map((delayMs) => ({ action: 'retry', delayMs }))
    )
    for (const code of [1, 2, 3, 4, null]) {
      expect(videoRetryDecision(url, code, 503, 0)).toEqual({ action: 'retry', delayMs: 1000 })
      expect(videoRetryDecision(url, code, 404, 0)).toEqual({ action: 'unavailable' })
      expect(videoRetryDecision(url, code, 410, 0)).toEqual({ action: 'unavailable' })
    }
    expect(videoRetryDecision('', null, null, 0)).toEqual({ action: 'unavailable' })
  })
})
