import { describe, expect, it } from 'vitest'
import { chooseHlsEngine, hlsPlaylistFor, hlsStartPosition, nativeHlsSrc } from './hls-playback'

describe('hls playback helpers', () => {
  it('finds the language playlist beside the MP4', () => {
    expect(hlsPlaylistFor('https://example.test/static/recordings/c/l/dubbed-en.mp4', 'en')).toBe(
      'https://example.test/static/recordings/c/l/hls/en.m3u8'
    )
    expect(hlsPlaylistFor('/static/recordings/c/l/original-ja.mp4', 'ja')).toBe(
      '/static/recordings/c/l/hls/ja.m3u8'
    )
    expect(hlsPlaylistFor('/static/recordings/c/l/audio.m4a', 'en')).toBeNull()
  })

  it('sets the start position before loading', () => {
    expect(hlsStartPosition(0)).toBe(-1)
    expect(hlsStartPosition(2649)).toBe(2649)
    expect(nativeHlsSrc('/x/hls/en.m3u8', 2649)).toBe('/x/hls/en.m3u8#t=2649.000')
    expect(nativeHlsSrc('/x/hls/en.m3u8', 0)).toBe('/x/hls/en.m3u8')
  })

  it('uses hls.js where MSE exists, native HLS on Safari, MP4 otherwise', () => {
    expect(chooseHlsEngine({ playlistAvailable: true, mseSupported: true, nativeHls: true })).toBe(
      'hlsjs'
    )
    expect(chooseHlsEngine({ playlistAvailable: true, mseSupported: false, nativeHls: true })).toBe(
      'native'
    )
    expect(
      chooseHlsEngine({ playlistAvailable: false, mseSupported: true, nativeHls: false })
    ).toBe('mp4')
    expect(
      chooseHlsEngine({ playlistAvailable: true, mseSupported: false, nativeHls: false })
    ).toBe('mp4')
  })
})
