import { describe, expect, it } from 'vitest'
import {
  chooseHlsEngine,
  hlsErrorAction,
  hlsPlaylistFor,
  hlsStartPosition,
  nativeHlsSrc,
} from './hls-playback'

describe('hls playback helpers', () => {
  it('accepts HLS playlist URLs and rejects MP4 or other media URLs', () => {
    expect(hlsPlaylistFor('https://example.test/static/recordings/c/l/hls/en.m3u8')).toBe(
      'https://example.test/static/recordings/c/l/hls/en.m3u8'
    )
    expect(hlsPlaylistFor('/static/recordings/c/l/hls/ja.m3u8?v=1')).toBe(
      '/static/recordings/c/l/hls/ja.m3u8?v=1'
    )
    expect(hlsPlaylistFor('https://example.test/static/recordings/c/l/dubbed-en.mp4')).toBeNull()
    expect(hlsPlaylistFor('/static/recordings/c/l/audio.m4a')).toBeNull()
    expect(hlsPlaylistFor('')).toBeNull()
  })

  it('sets the start position before loading', () => {
    expect(hlsStartPosition(0)).toBe(-1)
    expect(hlsStartPosition(2649)).toBe(2649)
    expect(nativeHlsSrc('/x/hls/en.m3u8', 2649)).toBe('/x/hls/en.m3u8#t=2649.000')
    expect(nativeHlsSrc('/x/hls/en.m3u8', 0)).toBe('/x/hls/en.m3u8')
  })

  it('uses hls.js where MSE exists, native HLS on Safari, and unsupported otherwise', () => {
    expect(chooseHlsEngine({ mseSupported: true, nativeHls: true })).toBe('hlsjs')
    expect(chooseHlsEngine({ mseSupported: false, nativeHls: true })).toBe('native')
    expect(chooseHlsEngine({ mseSupported: false, nativeHls: false })).toBe('unsupported')
  })

  it('marks terminal HLS errors as unavailable and retries transient ones', () => {
    expect(hlsErrorAction('networkError', 'manifestLoadError', 404, 0)).toBe('unavailable')
    expect(hlsErrorAction('networkError', 'manifestLoadError', 410, 0)).toBe('unavailable')
    expect(hlsErrorAction('networkError', 'manifestLoadError', 503, 0)).toBe('retry')
    expect(hlsErrorAction('mediaError', 'bufferAppendError', undefined, 0)).toBe('retry')
    expect(hlsErrorAction('mediaError', 'bufferAppendError', undefined, 1)).toBe('unavailable')
  })
})
