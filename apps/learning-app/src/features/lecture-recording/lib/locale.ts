import locales from '@quri/contracts/locales'
import type { RecordingMediaTrack, RecordingTranscriptLine } from '../types'

/** docs/multilingual-materials-contract.md と同じ優先順位（表示言語 -> en -> sourceLocale）で録画言語を解決する。 */
export function resolveRecordingLocale(
  displayLocale: string,
  availableLocales: readonly string[],
  sourceLocale: string
): string {
  const unique = Array.from(new Set(availableLocales.filter(Boolean)))
  if (unique.length === 0) return sourceLocale
  for (const candidate of [displayLocale, 'en', sourceLocale]) {
    if (unique.includes(candidate)) return candidate
  }
  return unique[0]!
}

/** ロケールマスタからネイティブ表示名を取得する。未知コードは大文字コードで返す。 */
export function getLocaleNativeLabel(locale: string): string {
  return locales.find((entry) => entry.code === locale)?.local_label ?? locale.toUpperCase()
}

/** ロケールマスタから書字方向（ltr / rtl）を取得する。 */
export function getLocaleTextDirection(locale: string): 'ltr' | 'rtl' {
  return locales.find((entry) => entry.code === locale)?.direction ?? 'ltr'
}

export interface ResolvedLineText {
  text: string
  locale: string
  direction: 'ltr' | 'rtl'
  isMachineTranslated: boolean
}

/** 指定言語のテキストをフォールバック順（selected -> en -> source -> 先頭）で解決する。 */
export function resolveLineText(
  line: RecordingTranscriptLine,
  selectedLocale: string,
  sourceLocale: string
): ResolvedLineText {
  // An explicitly empty English caption means there is nothing to show for this line.
  if (selectedLocale === 'en' && sourceLocale !== 'en' && line.text.en === '') {
    return { text: '', locale: 'en', direction: 'ltr', isMachineTranslated: false }
  }
  const candidates = [selectedLocale, 'en', sourceLocale, ...Object.keys(line.text)]
  for (const code of candidates) {
    const value = line.text[code]
    if (typeof value === 'string' && value.trim().length > 0) {
      const mt = line.machineTranslatedLocales?.includes(code) ?? code !== sourceLocale
      return {
        text: value,
        locale: code,
        direction: getLocaleTextDirection(code),
        isMachineTranslated: mt,
      }
    }
  }
  return {
    text: '',
    locale: sourceLocale,
    direction: getLocaleTextDirection(sourceLocale),
    isMachineTranslated: false,
  }
}

export interface ResolvedMediaTrack {
  locale: string
  track: RecordingMediaTrack
}

/** 指定言語の動画・音声トラックをフォールバック順（selected -> en -> source -> 先頭）で解決する。 */
export function resolveMediaTrack(
  media: Record<string, RecordingMediaTrack>,
  selectedLocale: string,
  sourceLocale: string
): ResolvedMediaTrack | null {
  const keys = Object.keys(media)
  if (keys.length === 0) return null
  for (const code of [selectedLocale, 'en', sourceLocale, ...keys]) {
    const track = media[code]
    if (track) return { locale: code, track }
  }
  return null
}

/** スライド document の解決（selected -> en -> source -> 先頭）。 */
export function resolveSlideDocument(
  documents: Record<string, string>,
  selectedLocale: string,
  sourceLocale: string
): { locale: string; documentRef: string } | null {
  const keys = Object.keys(documents)
  if (keys.length === 0) return null
  for (const code of [selectedLocale, 'en', sourceLocale, ...keys]) {
    const ref = documents[code]
    if (ref) return { locale: code, documentRef: ref }
  }
  return null
}

/** 現在の表示言語そのものの動画トラックがあるか（フォールバックなし）。講義画面の録画リンクの表示条件。 */
export function hasRecordingMediaForLocale(
  media: Record<string, RecordingMediaTrack> | null | undefined,
  locale: string
): boolean {
  if (!media || typeof media !== 'object') return false
  const track = media[locale]
  return Boolean(track && typeof track.videoUrl === 'string' && track.videoUrl.length > 0)
}
