// Byte-range HLS playlist lookup and engine choice for lecture recordings.

export type HlsLang = string

/** `hls/<lang>.m3u8` beside the MP4 the recording points at, or null when the URL is not an MP4. */
export function hlsPlaylistFor(videoUrl: string, locale: string): string | null {
  if (!videoUrl) return null
  const match = /^(.*\/)[^/?#]+\.mp4(\?[^#]*)?$/i.exec(videoUrl)
  if (!match) return null
  const lang = /^[a-z]{2,3}(-[a-z0-9]+)?$/i.test(locale) ? locale.toLowerCase() : 'en'
  return `${match[1]}hls/${lang}.m3u8`
}

/** Start position handed to the loader before any media is requested. */
export function hlsStartPosition(time: number): number {
  return Number.isFinite(time) && time > 0.2 ? time : -1
}

/** Native HLS (Safari) start: a media fragment makes Safari fetch the target segment first. */
export function nativeHlsSrc(playlist: string, time: number): string {
  return time > 0.2 ? `${playlist}#t=${time.toFixed(3)}` : playlist
}

export type HlsEngine = 'hlsjs' | 'native' | 'mp4'

export function chooseHlsEngine(input: {
  playlistAvailable: boolean
  mseSupported: boolean
  nativeHls: boolean
}): HlsEngine {
  if (!input.playlistAvailable) return 'mp4'
  if (input.mseSupported) return 'hlsjs'
  if (input.nativeHls) return 'native'
  return 'mp4'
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
): 'retry' | 'fallback' {
  if (type === 'networkError') {
    return status === 404 || status === 410 ? 'fallback' : 'retry'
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
    return 'fallback'
  }
  // Give a decoding or other media failure one HLS recovery attempt.
  if (type === 'mediaError' || type === 'muxError') return attempt > 0 ? 'fallback' : 'retry'
  return attempt > 0 ? 'fallback' : 'retry'
}
