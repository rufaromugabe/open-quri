const RECORDING_PATH_RE = /^\/courses\/[^/]+\/lectures\/[^/]+\/recording\/?$/

// In-app path of a citation link to a recording moment on this site, or null for other links.
export function recordingMomentPath(url: string, origin: string): string | null {
  try {
    const parsed = new URL(url, origin)
    if (parsed.origin !== origin) return null
    if (!RECORDING_PATH_RE.test(parsed.pathname)) return null
    const t = parsed.searchParams.get('t')
    if (t === null || !/^\d+(\.\d+)?$/.test(t)) return null
    return `${parsed.pathname}?t=${t}`
  } catch {
    return null
  }
}
