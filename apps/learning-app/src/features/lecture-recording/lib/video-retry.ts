// Decision used after a recording video reports a media error.
export function videoRetryDecision(
  videoUrl: string,
  errorCode: number | null | undefined,
  httpStatus: number | null,
  attempt: number
): { action: 'unavailable' } | { action: 'retry'; delayMs: number } {
  if (!videoUrl || httpStatus === 404) return { action: 'unavailable' }
  // Aborted (1), network (2), decode (3) and source (4) errors are retried
  // unless the server confirms that the recording does not exist.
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
