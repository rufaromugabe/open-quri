import { describe, it, expect } from 'vitest'
import {
  activeLineIndex,
  activeSlidePage,
  captionForTime,
  revealScrollTop,
} from './transcript-sync'
import type { RecordingSlideSegment, RecordingTranscriptLine } from '../types'

const LINES: RecordingTranscriptLine[] = [
  {
    idx: 0,
    start: 2,
    end: 10,
    speaker: 'Speaker',
    slidePage: 1,
    machineTranslatedLocales: ['en', 'ar'],
    text: { ja: '一行目', en: 'First line', ar: 'السطر الأول' },
  },
  {
    idx: 1,
    start: 15,
    end: 25,
    speaker: 'Speaker',
    slidePage: 2,
    machineTranslatedLocales: ['en', 'ar'],
    text: { ja: '二行目', en: 'Second line', ar: 'السطر الثاني' },
  },
]

const TIMELINE: RecordingSlideSegment[] = [
  { start: 0, end: 14, page: 1 },
  { start: 14, end: 30, page: 2 },
]

describe('transcript-sync', () => {
  it('finds active line index via binary search', () => {
    expect(activeLineIndex(LINES, 0)).toBeNull()
    expect(activeLineIndex(LINES, 2)).toBe(0)
    expect(activeLineIndex(LINES, 12)).toBe(0)
    expect(activeLineIndex(LINES, 15)).toBe(1)
    expect(activeLineIndex(LINES, 40)).toBe(1)
  })

  it('resolves active slide page from slideTimeline and falls back to lines', () => {
    expect(activeSlidePage(TIMELINE, LINES, 5)).toBe(1)
    expect(activeSlidePage(TIMELINE, LINES, 18)).toBe(2)
    expect(activeSlidePage([], LINES, 16)).toBe(2)
  })

  it('renders locale-aware captions and hides during silence gaps', () => {
    expect(captionForTime(LINES, 5, 'off', 'en', 'ja')).toBeNull()
    expect(captionForTime(LINES, 5, 'selected', 'ar', 'ja')).toEqual({
      text: 'السطر الأول',
      locale: 'ar',
      direction: 'rtl',
    })
    expect(captionForTime(LINES, 5, 'source', 'ar', 'ja')).toEqual({
      text: '一行目',
      locale: 'ja',
      direction: 'ltr',
    })
    // Gap after end + 0.4s
    expect(captionForTime(LINES, 11, 'selected', 'en', 'ja')).toBeNull()
  })

  it('computes revealScrollTop only when row is out of view', () => {
    expect(revealScrollTop(100, 40, 0, 400)).toBeNull()
    expect(revealScrollTop(500, 40, 0, 400)).toBe(380)
  })
})
