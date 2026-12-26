import { describe, it, expect } from 'vitest'
import { buildDemoRecording } from './recordings'

describe('recordings mock handler data', () => {
  it('provides synthetic transcript text in all 6 OpenQuri locales', () => {
    const rec = buildDemoRecording('ai-basics', 'lecture-01')
    expect(rec.sourceLocale).toBe('ja')
    expect(rec.availableLocales).toEqual(['ja', 'en', 'es', 'fr', 'ar', 'hi'])
    expect(rec.lines.length).toBeGreaterThanOrEqual(6)
    for (const line of rec.lines) {
      for (const locale of rec.availableLocales) {
        expect(line.text[locale]?.trim().length).toBeGreaterThan(0)
      }
    }
  })
})
