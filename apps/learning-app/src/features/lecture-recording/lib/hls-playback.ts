// Byte-range HLS playlist lookup and engine choice for lecture recordings.

export type HlsLang = string

/** The HLS playlist returned by the recording API, or null when the URL is not HLS. */
export function hlsPlaylistFor(videoUrl: string): string | null {
  if (!videoUrl) return null
  return /^[^#]+\.m3u8(?:\?[^#]*)?$/i.test(videoUrl) ? videoUrl : null
}

/** Start position handed to the loader before any media is requested. */
export function hlsStartPosition(time: number): number {
  return Number.isFinite(time) && time > 0.2 ? time : -1
}

/** Native HLS (Safari) start: a media fragment makes Safari fetch the target segment first. */
export function nativeHlsSrc(playlist: string, time: number): string {
  return time > 0.2 ? `${playlist}#t=${time.toFixed(3)}` : playlist
}

export type HlsEngine = 'hlsjs' | 'native' | 'unsupported'

export function chooseHlsEngine(input: {
  mseSupported: boolean
  nativeHls: boolean
}): HlsEngine {
  if (input.mseSupported) return 'hlsjs'
  if (input.nativeHls) return 'native'
  return 'unsupported'
}

/** Distinguish an absent playlist from a temporary failure to fetch it. */
export async function lookupPlaylist(
  playlist: string,
  signal?: AbortSignal
): Promise<'available' | 'missing' | 'retry'> {
  try {
    const res = await fetch(playlist, { method: 'GET', credentials: 'same-origin', signal })
    if (res.status === 404 || res.status === 410) return 'missing'
    if (!res.ok) return 'retry'
    const text = await res.text()
    return text.trimStart().startsWith('#EXTM3U') ? 'available' : 'missing'
  } catch {
    return 'retry'
  }
}

/** Same-origin basic-auth credentials must go with every playlist and segment request. */
export async function playlistExists(playlist: string, signal?: AbortSignal): Promise<boolean> {
  return (await lookupPlaylist(playlist, signal)) === 'available'
}

export function hlsErrorAction(
  type: string,
  details: string,
  status: number | undefined,
  attempt: number
): 'retry' | 'unavailable' {
  if (type === 'networkError') {
    return status === 404 || status === 410 ? 'unavailable' : 'retry'
  }
  if (
    [
      'manifestParsingError',
      'manifestIncompatibleCodecsError',
      'levelParsingError',
      'audioTrackParsingError',
      'fragParsingError',
      'levelEmptyError',
      'bufferAddCodecError',
      'bufferIncompatibleCodecsError',
      'attachMediaError',
    ].includes(details) ||
    type === 'keySystemError'
  ) {
    return 'unavailable'
  }
  // Give a decoding or other media failure one HLS recovery attempt.
  if (type === 'mediaError' || type === 'muxError') return attempt > 0 ? 'unavailable' : 'retry'
  return attempt > 0 ? 'unavailable' : 'retry'
}
