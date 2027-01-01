import { describe, it, expect } from 'vitest'
import {
  resolveRecordingLocale,
  getLocaleNativeLabel,
  getLocaleTextDirection,
  resolveLineText,
  resolveMediaTrack,
} from './locale'
import type { RecordingTranscriptLine } from '../types'

describe('lecture-recording locale helpers', () => {
  it('follows display -> en -> sourceLocale fallback order', () => {
    expect(resolveRecordingLocale('ar', ['ja', 'en', 'ar'], 'ja')).toBe('ar')
    expect(resolveRecordingLocale('fr', ['ja', 'en'], 'ja')).toBe('en')
    expect(resolveRecordingLocale('fr', ['ja', 'es'], 'ja')).toBe('ja')
    expect(resolveRecordingLocale('fr', ['es'], 'ja')).toBe('es')
  })

  it('reads native labels and text direction from locale master', () => {
    expect(getLocaleNativeLabel('ja')).toBe('日本語')
    expect(getLocaleNativeLabel('ar')).toBe('العربية')
    expect(getLocaleNativeLabel('hi')).toBe('हिन्दी')
    expect(getLocaleTextDirection('ar')).toBe('rtl')
    expect(getLocaleTextDirection('en')).toBe('ltr')
    expect(getLocaleTextDirection('ja')).toBe('ltr')
  })

  it('resolves line text with RTL direction and machine-translation flag', () => {
    const line: RecordingTranscriptLine = {
      idx: 0,
      start: 0,
      end: 10,
      speaker: 'Dr. Sato',
      slidePage: 1,
      machineTranslatedLocales: ['en', 'ar'],
      text: {
        ja: 'こんにちは',
        en: 'Hello',
        ar: 'مرحباً',
      },
    }

    const ar = resolveLineText(line, 'ar', 'ja')
    expect(ar).toEqual({
      text: 'مرحباً',
      locale: 'ar',
      direction: 'rtl',
      isMachineTranslated: true,
    })

    const ja = resolveLineText(line, 'ja', 'ja')
    expect(ja.isMachineTranslated).toBe(false)
    expect(ja.direction).toBe('ltr')

    // Missing locale falls back to English
    const fr = resolveLineText(line, 'fr', 'ja')
    expect(fr.locale).toBe('en')
    expect(fr.text).toBe('Hello')
  })

  it('resolves media track with fallback to en then sourceLocale', () => {
    const media = {
      ja: { videoUrl: '/hls/ja.m3u8', audioLabel: '日本語' },
      en: { videoUrl: '/hls/en.m3u8', audioLabel: 'English', machineTranslated: true },
    }
    expect(resolveMediaTrack(media, 'hi', 'ja')?.locale).toBe('en')
    expect(resolveMediaTrack({ ja: media.ja }, 'hi', 'ja')?.locale).toBe('ja')
  })
})
