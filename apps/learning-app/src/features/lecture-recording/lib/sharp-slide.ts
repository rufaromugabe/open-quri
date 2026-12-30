export const SHARP_SLIDE_MIN_SCALE = 1.4
export const SHARP_SLIDE_MIN_BUFFER_SECONDS = 20

export type SlideConnection = {
  saveData?: boolean
  effectiveType?: string
  addEventListener?: (type: string, listener: () => void) => void
  removeEventListener?: (type: string, listener: () => void) => void
}

export function currentConnection(): SlideConnection | undefined {
  if (typeof navigator === 'undefined') return undefined
  return (navigator as Navigator & { connection?: SlideConnection }).connection
}

type Ranges = { length: number; start(index: number): number; end(index: number): number }

export function bufferedAhead(
  buffered: Ranges,
  currentTime: number
): { end: number; seconds: number } {
  let end = currentTime
  for (let i = 0; i < buffered.length; i++) {
    const start = buffered.start(i)
    const stop = buffered.end(i)
    if (start <= end + 0.25 && stop > end) end = stop
  }
  return { end, seconds: Math.max(0, end - currentTime) }
}

export function shouldLoadSharpSlide(input: {
  deviceWidth: number
  sourceWidth: number
  currentTime: number
  duration: number
  buffered: Ranges
  connection?: SlideConnection
}): boolean {
  const { deviceWidth, sourceWidth, currentTime, duration, buffered, connection } = input
  if (sourceWidth <= 0 || deviceWidth < sourceWidth * SHARP_SLIDE_MIN_SCALE) return false
  if (connection) {
    if (connection.saveData) return false
    if (['slow-2g', '2g', '3g'].includes(connection.effectiveType ?? '')) return false
  }
  const ahead = bufferedAhead(buffered, currentTime)
  if (ahead.seconds >= SHARP_SLIDE_MIN_BUFFER_SECONDS) return true
  return (
    Number.isFinite(duration) && duration > 0 && ahead.seconds > 0 && ahead.end >= duration - 0.5
  )
}
