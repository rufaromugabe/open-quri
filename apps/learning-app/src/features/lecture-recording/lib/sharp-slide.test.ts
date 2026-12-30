import { describe, it, expect } from 'vitest'
import { shouldLoadSharpSlide } from './sharp-slide'

const ranges = (...pairs: [number, number][]) => ({
  length: pairs.length,
  start: (i: number) => pairs[i]![0],
  end: (i: number) => pairs[i]![1],
})

describe('sharp slide decision', () => {
  it('loads a sharp slide only on a large stage with enough video buffered and a good connection', () => {
    const base = {
      deviceWidth: 1344,
      sourceWidth: 960,
      currentTime: 10,
      duration: 300,
      buffered: ranges([0, 30]),
    }
    expect(shouldLoadSharpSlide(base)).toBe(true)
    expect(shouldLoadSharpSlide({ ...base, connection: { effectiveType: '4g' } })).toBe(true)
    expect(shouldLoadSharpSlide({ ...base, deviceWidth: 1080 })).toBe(false)
    expect(shouldLoadSharpSlide({ ...base, buffered: ranges([0, 29]) })).toBe(false)
    expect(shouldLoadSharpSlide({ ...base, buffered: ranges([40, 100]) })).toBe(false)
    expect(shouldLoadSharpSlide({ ...base, currentTime: 295, buffered: ranges([290, 300]) })).toBe(
      true
    )
    expect(shouldLoadSharpSlide({ ...base, connection: { saveData: true } })).toBe(false)
    for (const effectiveType of ['slow-2g', '2g', '3g']) {
      expect(shouldLoadSharpSlide({ ...base, connection: { effectiveType } })).toBe(false)
    }
  })
})
