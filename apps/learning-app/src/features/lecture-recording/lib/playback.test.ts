import { describe, it, expect } from 'vitest'
import { formatTime, clampSeekTime } from './playback'

describe('playback helpers', () => {
  it('formats seconds as mm:ss or h:mm:ss', () => {
    expect(formatTime(0)).toBe('0:00')
    expect(formatTime(65)).toBe('1:05')
    expect(formatTime(3661)).toBe('1:01:01')
    expect(formatTime(-5)).toBe('0:00')
  })

  it('clamps seek times within [0, duration]', () => {
    expect(clampSeekTime(-3, 90)).toBe(0)
    expect(clampSeekTime(45, 90)).toBe(45)
    expect(clampSeekTime(120, 90)).toBe(90)
  })
})
