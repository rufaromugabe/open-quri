import type { CaptionMode, RecordingSlideSegment, RecordingTranscriptLine } from '../types'
import { resolveLineText } from './locale'

/** 開始済みの最後の行インデックスを二分探索で返す。最初の行より前は null。 */
export function activeLineIndex(
  lines: ReadonlyArray<{ start: number }>,
  time: number
): number | null {
  if (lines.length === 0 || time < lines[0]!.start) return null
  let lo = 0
  let hi = lines.length - 1
  let answer = 0
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (lines[mid]!.start <= time + 1e-6) {
      answer = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return answer
}

/** 再生時刻に対応する slideTimeline の区間（隙間は null）。 */
export function activeSlideSegment(
  slideTimeline: readonly RecordingSlideSegment[],
  time: number
): RecordingSlideSegment | null {
  if (slideTimeline.length === 0) return null
  let lo = 0
  let hi = slideTimeline.length - 1
  let candidate = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (slideTimeline[mid]!.start <= time + 1e-6) {
      candidate = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  if (candidate < 0) return null
  const seg = slideTimeline[candidate]!
  return time <= seg.end + 0.05 ? seg : null
}

/** 再生時刻に対応するスライドの 1 始まりページ番号を返す（slideTimeline 優先で隙間は null、タイムラインが空なら発話行から補完）。 */
export function activeSlidePage(
  slideTimeline: readonly RecordingSlideSegment[],
  lines: readonly RecordingTranscriptLine[],
  time: number
): number | null {
  if (slideTimeline.length > 0) {
    return activeSlideSegment(slideTimeline, time)?.page ?? null
  }
  const idx = activeLineIndex(lines, time)
  if (idx === null) return null
  return lines[idx]?.slidePage ?? null
}

export interface ActiveCaption {
  text: string
  locale: string
  direction: 'ltr' | 'rtl'
}

/** 動画上に重ねる字幕を返す。発話の合間（end + 0.4s 以降）は非表示。 */
export function captionForTime(
  lines: readonly RecordingTranscriptLine[],
  time: number,
  mode: CaptionMode,
  selectedLocale: string,
  sourceLocale: string
): ActiveCaption | null {
  if (mode === 'off') return null
  const idx = activeLineIndex(lines, time)
  if (idx === null) return null
  const line = lines[idx]!
  if (time > line.end + 0.4) return null
  const targetLocale = mode === 'source' ? sourceLocale : selectedLocale
  const resolved = resolveLineText(line, targetLocale, sourceLocale)
  const text = resolved.text.replace(/\s+/g, ' ').trim()
  if (!text) return null
  return {
    text,
    locale: resolved.locale,
    direction: resolved.direction,
  }
}

/** 行をリスト内に収める新しい scrollTop を返す（すでに見えていれば null）。 */
export function revealScrollTop(
  rowTop: number,
  rowHeight: number,
  scrollTop: number,
  viewHeight: number,
  margin = 24
): number | null {
  const visible =
    rowTop >= scrollTop + margin && rowTop + rowHeight <= scrollTop + viewHeight - margin
  if (visible) return null
  return Math.max(0, Math.round(rowTop - Math.max(margin, (viewHeight - rowHeight) / 3)))
}
