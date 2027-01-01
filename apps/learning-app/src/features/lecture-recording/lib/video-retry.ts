// Decision used after a recording HLS stream reports a media error.
export function videoRetryDecision(
  videoUrl: string,
  errorCode: number | null | undefined,
  httpStatus: number | null,
  attempt: number
): { action: 'unavailable' } | { action: 'retry'; delayMs: number } {
  if (!videoUrl || httpStatus === 404 || httpStatus === 410) return { action: 'unavailable' }
  // Retry aborted, network, decode and source errors unless the server confirms the recording is missing.
  switch (errorCode) {
    case 1:
    case 2:
    case 3:
    case 4:
    default:
      break
  }
  return { action: 'retry', delayMs: attempt < 4 ? 1000 * 2 ** Math.max(0, attempt) : 15000 }
}

/** Ask for one byte only; a failed request does not mean the recording is missing. */
export async function checkVideoStatus(
  videoUrl: string,
  signal?: AbortSignal
): Promise<number | null> {
  try {
    const response = await fetch(videoUrl, {
      method: 'GET',
      headers: { Range: 'bytes=0-0' },
      credentials: 'same-origin',
      cache: 'no-store',
      signal,
    })
    void response.body?.cancel().catch(() => undefined)
    return response.status
  } catch {
    return null
  }
}
