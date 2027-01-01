import { recordingMomentPath } from '@/lib/recording-moment-link'

/** Fragment the server adds to recording links it placed inside an answer. */
export const MOMENT_CHIP_FRAGMENT = '#quri-moment'

/** Event a chip sends when the lecture's player is on the same page. */
export const RECORDING_SEEK_EVENT = 'quri:recording-seek'

export interface RecordingSeekDetail {
  /** In-app recording path, e.g. /courses/a/lectures/b/recording */
  path: string
  seconds: number
  /** Optional range end on the source timeline, when the link carries &end=<seconds>. */
  endSeconds?: number | null
  /** Set by the player that handled the seek. */
  handled: boolean
}

const CHIP_RE =
  /[ \t]*\[(\d{1,2}:\d{2}(?::\d{2})?(?:[–-]\d{1,2}:\d{2}(?::\d{2})?)?)\]\((\/courses\/[^/\s)]+\/lectures\/[^/\s)]+\/recording\?t=\d+(?:\.\d+)?(?:&end=\d+(?:\.\d+)?)?)#quri-moment\)/g

export interface MomentChip {
  label: string
  /** In-app path with ?t=<seconds> (and optional &end=<seconds>) */
  path: string
  recordingPath: string
  seconds: number
  endSeconds: number | null
}

function parseQueryTimes(query: string | undefined): { seconds: number; endSeconds: number | null } {
  const params = new URLSearchParams(query)
  const seconds = Number(params.get('t'))
  const rawEnd = params.get('end')
  const endNum = rawEnd !== null ? Number(rawEnd) : NaN
  const endSeconds = Number.isFinite(endNum) && endNum > seconds ? endNum : null
  return { seconds, endSeconds }
}

/** A markdown link the server placed inside an answer, or null for any other link. */
export function momentChipFromLink(href: string | undefined, origin: string): MomentChip | null {
  if (!href || !href.endsWith(MOMENT_CHIP_FRAGMENT)) return null
  const target = href.slice(0, -MOMENT_CHIP_FRAGMENT.length)
  const path = recordingMomentPath(target, origin)
  if (path === null) return null
  const [recordingPath, query] = path.split('?')
  const { seconds, endSeconds } = parseQueryTimes(query)
  return {
    label: '',
    path,
    recordingPath,
    seconds,
    endSeconds,
  }
}

/** Recording moments placed inside an answer, as recording path + start (and optional end). */
export function placedMoments(content: string): Set<string> {
  const placed = new Set<string>()
  for (const match of content.matchAll(CHIP_RE)) {
    const path = match[2]
    const [recordingPath, query] = path.split('?')
    const { seconds, endSeconds } = parseQueryTimes(query)
    placed.add(momentKey(recordingPath, seconds, endSeconds))
  }
  return placed
}

export function momentKey(
  recordingPath: string,
  seconds: number,
  endSeconds?: number | null
): string {
  const base = recordingPath + '|' + seconds.toFixed(2)
  return endSeconds != null && Number.isFinite(endSeconds) && endSeconds > seconds
    ? base + '|' + endSeconds.toFixed(2)
    : base
}

/** The answer text without inline moment links, for copying. */
export function stripMomentChips(content: string): string {
  return content.replace(CHIP_RE, '')
}

/** Citations to list under an answer: recording moments shown inline are left out. */
export function citationsOutsideAnswer<
  T extends { documentType?: string; externalUrl?: string | null },
>(content: string, citations: T[], origin: string): T[] {
  const placed = placedMoments(content)
  if (placed.size === 0) return citations
  return citations.filter((citation) => {
    if (citation.documentType !== 'link' || !citation.externalUrl) return true
    const path = recordingMomentPath(citation.externalUrl, origin)
    if (path === null) return true
    const [recordingPath, query] = path.split('?')
    const { seconds, endSeconds } = parseQueryTimes(query)
    return !placed.has(momentKey(recordingPath, seconds, endSeconds))
  })
}
