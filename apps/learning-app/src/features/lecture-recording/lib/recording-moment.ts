export interface MomentRange {
  start: number
  end: number
}

// Links to a moment use the transcript timeline; map that second onto the track being played.
export function parseMomentParam(value: string | null): number | null {
  if (value === null || !/^\d+(\.\d+)?$/.test(value.trim())) return null
  const seconds = Number(value)
  return Number.isFinite(seconds) ? seconds : null
}

export function parseMomentRange(
  startValue: string | null,
  endValue: string | null
): MomentRange | null {
  const start = parseMomentParam(startValue)
  const end = parseMomentParam(endValue)
  if (start === null || end === null || end <= start) return null
  return { start, end }
}

export function isLineInMomentRange(
  line: { start: number; end: number },
  range: MomentRange | null
): boolean {
  if (!range) return false
  if (line.start >= range.start - 0.05 && line.end <= range.end + 0.05) return true
  return line.end > range.start + 0.05 && line.start < range.end - 0.05
}

export function mapSourceTimeToTrack(
  sourceTime: number,
  sourceDuration: number,
  trackDuration: number | null
): number {
  if (!Number.isFinite(sourceTime) || sourceTime < 0) return 0
  if (
    trackDuration === null ||
    !Number.isFinite(trackDuration) ||
    trackDuration <= 0 ||
    !Number.isFinite(sourceDuration) ||
    sourceDuration <= 0
  ) {
    return sourceTime
  }
  const ratio = trackDuration / sourceDuration
  // Same timeline, or a track only cut at the end: keep the second. Re-timed tracks scale.
  const mapped = Math.abs(ratio - 1) > 0.05 ? sourceTime * ratio : sourceTime
  return Math.min(mapped, trackDuration)
}
