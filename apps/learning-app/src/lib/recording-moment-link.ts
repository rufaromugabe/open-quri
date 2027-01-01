const RECORDING_PATH_RE = /^\/courses\/[^/]+\/lectures\/[^/]+\/recording\/?$/
const SECONDS_RE = /^\d+(\.\d+)?$/

// In-app path of a citation link to a recording moment on this site, or null for other links.
export function recordingMomentPath(url: string, origin: string): string | null {
  try {
    const parsed = new URL(url, origin)
    if (parsed.origin !== origin) return null
    if (!RECORDING_PATH_RE.test(parsed.pathname)) return null
    const t = parsed.searchParams.get('t')
    if (t === null || !SECONDS_RE.test(t)) return null
    const end = parsed.searchParams.get('end')
    if (end !== null && SECONDS_RE.test(end) && Number(end) > Number(t)) {
      return `${parsed.pathname}?t=${t}&end=${end}`
    }
    return `${parsed.pathname}?t=${t}`
  } catch {
    return null
  }
}
