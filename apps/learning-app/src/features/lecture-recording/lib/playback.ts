export const PLAYBACK_RATES = [0.75, 1, 1.25, 1.5, 2] as const

/** 秒数を mm:ss または h:mm:ss 形式に整形する。 */
export function formatTime(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0
  const hours = Math.floor(safe / 3600)
  const mins = Math.floor((safe % 3600) / 60)
  const secs = safe % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  if (hours > 0) return `${hours}:${pad(mins)}:${pad(secs)}`
  return `${mins}:${pad(secs)}`
}

/** シーク時刻を [0, duration] に丸める。 */
export function clampSeekTime(time: number, duration: number): number {
  if (!Number.isFinite(time) || time < 0) return 0
  if (Number.isFinite(duration) && duration > 0 && time > duration) return duration
  return time
}
