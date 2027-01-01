import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import createQueryClient from 'openapi-react-query'
import { ApiProvider } from '@/lib/api-context'
import { api } from '@/lib/api'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'
import { RecordingScreen } from '@/components/screen/recording/recording-screen'
import type { LectureRecording } from '@/features/lecture-recording'

vi.mock('@quri/material-viewer', () => ({
  PdfViewer: ({ url, initialPage }: { url: string; initialPage?: number }) => (
    <div data-testid="mock-pdf-viewer" data-initial-page={initialPage}>
      {url}
    </div>
  ),
}))

// pdf.js は jsdom で動かないため、描画済みキャンバスを同期的に返すスタブに置き換える
const rendered: string[] = []
vi.mock('@/features/lecture-recording/lib/pdf-page-cache', () => ({
  getCachedSlidePage: (url: string, page: number) => {
    const c = document.createElement('canvas')
    c.dataset.key = `${url}#${page}`
    return c
  },
  renderSlidePage: async (url: string, page: number) => {
    rendered.push(`${url}#${page}`)
    return document.createElement('canvas')
  },
  slidePageCount: async () => 10,
  slidePageImageWidth: () => null,
  loadSharpSlidePage: async () => null,
  resetSlidePageCache: () => undefined,
}))

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ApiProvider value={{ api: createQueryClient(api), client: api }}>{ui}</ApiProvider>
    </QueryClientProvider>
  )
}

interface Options {
  recording?: LectureRecording
  selectedLocale?: string
  captionMode?: 'off' | 'selected' | 'source'
}

function renderScreen(opts: Options = {}) {
  const recording = opts.recording ?? buildDemoRecording('ai-basics', 'lecture-01')
  const handlers = {
    onCaptionModeChange: vi.fn(),
    onPlaybackRateChange: vi.fn(),
    onBack: vi.fn(),
  }
  const locale = opts.selectedLocale ?? 'en'
  const utils = renderWithProviders(
    <RecordingScreen
      lectureTitle="Lecture 1"
      recording={recording}
      selectedLocale={locale}
      captionMode={opts.captionMode ?? 'selected'}
      playbackRate={1}
      searchQuery=""
      onBack={handlers.onBack}
      onCaptionModeChange={handlers.onCaptionModeChange}
      onPlaybackRateChange={handlers.onPlaybackRateChange}
      onSearchQueryChange={vi.fn()}
    />
  )
  return { ...utils, handlers, recording }
}

function withSpeakerBox(recording: LectureRecording): LectureRecording {
  return {
    ...recording,
    speakerBox: { x: 0, y: 0.72, width: 0.23, height: 0.28, position: 'bottom-left' },
  }
}

/** 30〜40 秒がスライドなし区間になる録画 */
function withNoSlideGap(recording: LectureRecording): LectureRecording {
  return {
    ...recording,
    slideTimeline: [
      { start: 0, end: 30, page: 1 },
      { start: 40, end: 96, page: 3 },
    ],
    lines: recording.lines.map((line) =>
      line.start >= 30 && line.start < 40 ? { ...line, slidePage: null } : line
    ),
  }
}

async function releaseHold() {
  const video = screen.getByTestId('stage-video') as HTMLVideoElement
  Object.defineProperty(video, 'readyState', { value: 4, configurable: true })
  await waitFor(() =>
    expect(screen.getByTestId('stage-hold')).toHaveAttribute('data-held', 'false')
  )
}

function seekVideo(time: number) {
  const video = screen.getByTestId('stage-video') as HTMLVideoElement
  Object.defineProperty(video, 'currentTime', { value: time, writable: true, configurable: true })
  fireEvent.timeUpdate(video)
  return video
}

describe('Unified recording stage', () => {
  beforeEach(() => {
    useLocaleStore.setState({ locale: 'en' })
    rendered.length = 0
    vi.spyOn(HTMLMediaElement.prototype, 'canPlayType').mockImplementation((type: string) =>
      type === 'application/vnd.apple.mpegurl' ? 'maybe' : ''
    )
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      if (url.includes('.m3u8')) {
        return new Response('#EXTM3U\n#EXT-X-VERSION:3\n', { status: 200 })
      }
      return new Response('', { status: 404 })
    })
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      fillRect: vi.fn(),
      drawImage: vi.fn(),
      setTransform: vi.fn(),
      fillStyle: '',
      imageSmoothingEnabled: true,
      imageSmoothingQuality: 'high',
    } as unknown as CanvasRenderingContext2D)
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
      width: 960,
      height: 540,
      top: 0,
      left: 0,
      right: 960,
      bottom: 540,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    } as DOMRect)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders a single unified stage with no slide side pane by default', () => {
    renderScreen()
    expect(screen.getByTestId('unified-recording-stage')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /compare/i })).not.toBeInTheDocument()
    const video = screen.getByTestId('stage-video')
    expect(video).not.toHaveAttribute('controls')
    expect(video).toHaveAttribute('crossorigin', 'anonymous')
    expect(screen.getByRole('region', { name: 'Transcript' })).toBeInTheDocument()
  })

  it('shows the localized slide canvas while a slide is on screen', () => {
    renderScreen()
    const canvas = screen.getByTestId('stage-slide-canvas')
    expect(canvas).toHaveAttribute('data-visible', 'true')
    expect(canvas).toHaveAttribute('data-page', '1')
    act(() => {
      seekVideo(50)
    })
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-page', '3')
  })

  it('passes the original video through when the slide page is null', () => {
    renderScreen({ recording: withNoSlideGap(buildDemoRecording('ai-basics', 'lecture-01')) })
    act(() => {
      seekVideo(35)
    })
    const canvas = screen.getByTestId('stage-slide-canvas')
    expect(canvas).toHaveAttribute('data-visible', 'false')
    expect(screen.queryByTestId('stage-speaker-pip')).not.toBeInTheDocument()
  })

  it('shows the speaker PiP only when speakerBox is defined and a slide is shown', () => {
    const { unmount } = renderScreen()
    expect(screen.queryByTestId('stage-speaker-pip')).not.toBeInTheDocument()
    unmount()

    renderScreen({ recording: withSpeakerBox(buildDemoRecording('ai-basics', 'lecture-01')) })
    const pip = screen.getByTestId('stage-speaker-pip')
    expect(pip).toHaveAttribute('data-visible', 'true')
    act(() => {
      seekVideo(10)
    })
    expect(screen.getByTestId('stage-speaker-pip')).toHaveAttribute('data-visible', 'true')
  })

  it('hides the speaker PiP during no-slide segments', () => {
    renderScreen({
      recording: withSpeakerBox(withNoSlideGap(buildDemoRecording('ai-basics', 'lecture-01'))),
    })
    expect(screen.getByTestId('stage-speaker-pip')).toHaveAttribute('data-visible', 'true')
    act(() => {
      seekVideo(35)
    })
    expect(screen.getByTestId('stage-speaker-pip')).toHaveAttribute('data-visible', 'false')
  })

  it('toggles play/pause from the controls and from clicking the stage', async () => {
    renderScreen()
    await releaseHold()
    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    const play = vi.spyOn(video, 'play').mockImplementation(async () => {
      fireEvent.play(video)
    })
    const pause = vi.spyOn(video, 'pause').mockImplementation(() => {
      fireEvent.pause(video)
    })
    fireEvent.click(screen.getByRole('button', { name: 'Play' }))
    expect(play).toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    expect(pause).toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('stage-click-layer'))
    expect(play).toHaveBeenCalledTimes(2)
  })

  it('supports keyboard shortcuts on the stage', async () => {
    renderScreen()
    const stage = screen.getByTestId('unified-recording-stage')
    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    let t = 20
    Object.defineProperty(video, 'currentTime', {
      get: () => t,
      set: (v: number) => {
        t = v
      },
      configurable: true,
    })
    fireEvent.timeUpdate(video)
    fireEvent.keyDown(stage, { key: 'ArrowRight' })
    expect(t).toBe(25)
    fireEvent.keyDown(stage, { key: 'ArrowLeft' })
    expect(t).toBe(20)
    const pause = vi.spyOn(video, 'pause').mockImplementation(() => undefined)
    fireEvent.play(video)
    await releaseHold()
    fireEvent.keyDown(stage, { key: 'k' })
    expect(pause).toHaveBeenCalled()
  })

  it('seeks with the scrub bar and marks slide-cue transitions', () => {
    renderScreen()
    const scrubber = screen.getByTestId('stage-scrubber')
    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    let t = 0
    Object.defineProperty(video, 'currentTime', {
      get: () => t,
      set: (v: number) => {
        t = v
      },
      configurable: true,
    })
    fireEvent.pointerDown(scrubber, { clientX: 480, pointerId: 1 })
    expect(t).toBeCloseTo(48)
    // デモ録画は 24/48/72 秒にスライド切替がある
    expect(screen.getAllByTestId('stage-cue-tick')).toHaveLength(3)
  })

  it('toggles captions with the CC button', () => {
    const { handlers } = renderScreen()
    expect(screen.getByTestId('recording-caption-overlay')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Captions' }))
    expect(handlers.onCaptionModeChange).toHaveBeenCalledWith('off')
  })

  it('hides captions when caption mode is off', () => {
    renderScreen({ captionMode: 'off' })
    expect(screen.queryByTestId('recording-caption-overlay')).not.toBeInTheDocument()
  })

  it('has no language menu in the player controls', () => {
    renderScreen()
    expect(screen.queryByLabelText('Playback language')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Slide language')).not.toBeInTheDocument()
  })

  it('requests fullscreen on the stage container', () => {
    renderScreen()
    const stage = screen.getByTestId('unified-recording-stage')
    const request = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(stage, 'requestFullscreen', { value: request, configurable: true })
    fireEvent.click(screen.getByRole('button', { name: 'Fullscreen' }))
    expect(request).toHaveBeenCalled()
  })

  it('places an overlapping speakerBox at its exact normalized coordinates with no card styling', () => {
    renderScreen({ recording: withSpeakerBox(buildDemoRecording('ai-basics', 'lecture-01')) })
    const pip = screen.getByTestId('stage-speaker-pip')
    // mocked stage is 960x540, 16:9 video fills it
    expect(pip.style.left).toBe('0px')
    expect(pip.style.top).toBe(0.72 * 540 + 'px')
    expect(pip.style.width).toBe(0.23 * 960 + 'px')
    expect(pip.style.height).toBe(0.28 * 540 + 'px')
    expect(pip.className).toContain('rounded-none')
    expect(pip.className).not.toMatch(/shadow-\[|ring-|bottom-/)
    const slide = screen.getByTestId('stage-slide-canvas')
    expect(slide.style.left).toBe('0px')
    expect(slide.style.top).toBe('0px')
    expect(slide.style.width).toBe('960px')
    expect(slide.style.height).toBe('540px')
  })

  it('keeps the speakerBox fixed in place when the controls show or hide', () => {
    renderScreen({ recording: withSpeakerBox(buildDemoRecording('ai-basics', 'lecture-01')) })
    const before = screen.getByTestId('stage-speaker-pip').getAttribute('style')
    const stage = screen.getByTestId('unified-recording-stage')
    fireEvent.pointerMove(stage)
    expect(screen.getByTestId('stage-speaker-pip').getAttribute('style')).toBe(before)
  })

  it('draws the translated slide only inside slideRegion and leaves a non-overlapping speaker as native video', () => {
    const recording: LectureRecording = {
      ...withSpeakerBox(buildDemoRecording('ai-basics', 'lecture-01')),
      slideRegion: { x: 0.2406, y: 0.0083, width: 0.7578, height: 0.7569 },
    }
    renderScreen({ recording })
    const slide = screen.getByTestId('stage-slide-canvas')
    expect(slide.style.left).toBe(0.2406 * 960 + 'px')
    expect(slide.style.top).toBe(0.0083 * 540 + 'px')
    expect(slide.style.width).toBe(0.7578 * 960 + 'px')
    expect(slide.style.height).toBe(0.7569 * 540 + 'px')
    // speaker box (x 0..0.23) is left of the slide region, so no overlay is drawn on top
    expect(screen.queryByTestId('stage-speaker-pip')).not.toBeInTheDocument()
  })

  it('still paints the speakerBox when it overlaps the slideRegion', () => {
    const recording: LectureRecording = {
      ...buildDemoRecording('ai-basics', 'lecture-01'),
      speakerBox: { x: 0.75, y: 0.7, width: 0.25, height: 0.3 },
      slideRegion: { x: 0.2, y: 0, width: 0.8, height: 1 },
    }
    renderScreen({ recording })
    const pip = screen.getByTestId('stage-speaker-pip')
    expect(pip.style.left).toBe(0.75 * 960 + 'px')
    expect(pip.style.top).toBe(0.7 * 540 + 'px')
    expect(pip.style.width).toBe(0.25 * 960 + 'px')
    expect(pip.style.height).toBe(0.3 * 540 + 'px')
  })

  it('locks landscape on fullscreen and unlocks when fullscreen ends', async () => {
    const lock = vi.fn().mockResolvedValue(undefined)
    const unlock = vi.fn()
    Object.defineProperty(window.screen, 'orientation', {
      value: { lock, unlock },
      configurable: true,
    })
    renderScreen()
    const stage = screen.getByTestId('unified-recording-stage')
    Object.defineProperty(stage, 'requestFullscreen', {
      value: vi.fn().mockResolvedValue(undefined),
      configurable: true,
    })
    Object.defineProperty(document, 'fullscreenElement', { value: null, configurable: true })
    await act(async () => {
      fireEvent.click(screen.getByTestId('stage-fullscreen'))
    })
    Object.defineProperty(document, 'fullscreenElement', { value: stage, configurable: true })
    act(() => {
      document.dispatchEvent(new Event('fullscreenchange'))
    })
    expect(lock).toHaveBeenCalledWith('landscape')

    Object.defineProperty(document, 'fullscreenElement', { value: null, configurable: true })
    act(() => {
      document.dispatchEvent(new Event('fullscreenchange'))
    })
    expect(unlock).toHaveBeenCalled()
  })

  it('does not throw when orientation lock is unsupported', async () => {
    Object.defineProperty(window.screen, 'orientation', { value: undefined, configurable: true })
    renderScreen()
    const stage = screen.getByTestId('unified-recording-stage')
    Object.defineProperty(stage, 'requestFullscreen', {
      value: vi.fn().mockResolvedValue(undefined),
      configurable: true,
    })
    await act(async () => {
      fireEvent.click(screen.getByTestId('stage-fullscreen'))
    })
    Object.defineProperty(document, 'fullscreenElement', { value: null, configurable: true })
    expect(() =>
      act(() => {
        document.dispatchEvent(new Event('fullscreenchange'))
      })
    ).not.toThrow()
  })

  it('paints the slide canvas at the device pixel ratio up to 4x with high-quality smoothing', () => {
    Object.defineProperty(window, 'devicePixelRatio', { value: 3, configurable: true })
    const drawImage = vi.fn()
    const ctx = {
      fillRect: vi.fn(),
      drawImage,
      fillStyle: '',
      imageSmoothingEnabled: false,
      imageSmoothingQuality: 'low',
    }
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      ctx as unknown as CanvasRenderingContext2D
    )
    vi.spyOn(HTMLCanvasElement.prototype, 'clientWidth', 'get').mockReturnValue(360)
    vi.spyOn(HTMLCanvasElement.prototype, 'clientHeight', 'get').mockReturnValue(203)
    renderScreen()
    const canvas = screen.getByTestId('stage-slide-canvas') as HTMLCanvasElement
    expect(canvas).toHaveAttribute('data-visible', 'true')
    expect(canvas.width).toBe(1080)
    expect(canvas.height).toBe(609)
    expect(ctx.imageSmoothingEnabled).toBe(true)
    expect(ctx.imageSmoothingQuality).toBe('high')
    expect(drawImage).toHaveBeenCalled()
  })

  it('does not paint the slide canvas at the default 300x150 size before layout', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'clientWidth', 'get').mockReturnValue(0)
    vi.spyOn(HTMLCanvasElement.prototype, 'clientHeight', 'get').mockReturnValue(0)
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
      width: 0,
      height: 0,
      top: 0,
      left: 0,
      right: 0,
      bottom: 0,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    } as DOMRect)
    renderScreen()
    const canvas = screen.getByTestId('stage-slide-canvas') as HTMLCanvasElement
    expect(canvas.width).toBe(300)
    expect(canvas).toHaveAttribute('data-visible', 'false')
  })

  it('keeps the fullscreen button in the control bar', () => {
    renderScreen()
    const fs = screen.getByTestId('stage-fullscreen')
    expect(fs.className).toContain('shrink-0')
    expect(screen.getByTestId('stage-controls')).toContainElement(fs)
  })

  it('uses a segment slide region when the segment has one, else the recording region', () => {
    const recording: LectureRecording = {
      ...buildDemoRecording('ai-basics', 'lecture-01'),
      slideRegion: { x: 0.25, y: 0, width: 0.75, height: 0.75 },
      slideTimeline: [
        { start: 0, end: 10, page: 1, slideRegion: { x: 0, y: 0, width: 1, height: 1 } },
        { start: 10, end: 90, page: 3 },
      ],
    }
    renderScreen({ recording })
    const slide = screen.getByTestId('stage-slide-canvas')
    expect(slide.style.left).toBe('0px')
    expect(slide.style.width).toBe('960px')
    act(() => {
      seekVideo(25)
    })
    const later = screen.getByTestId('stage-slide-canvas')
    expect(later.style.left).toBe(0.25 * 960 + 'px')
  })

  it('shows the deck named by the segment for the selected language only', () => {
    const base = buildDemoRecording('ai-basics', 'lecture-01')
    const recording: LectureRecording = {
      ...base,
      slideTimeline: [
        { start: 0, end: 10, page: 2, documents: { en: '/static/other-en.pdf' } },
        { start: 10, end: 90, page: 3 },
      ],
    }
    const first = renderScreen({ recording, selectedLocale: 'en' })
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-page', '2')
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-visible', 'true')
    first.unmount()
    renderScreen({ recording, selectedLocale: 'ja' })
    const canvas = screen.getByTestId('stage-slide-canvas')
    expect(canvas).toHaveAttribute('data-visible', 'false')
  })

  it('holds the whole picture instead of showing a black slide area while a slide is not ready', () => {
    renderScreen()
    const hold = screen.getByTestId('stage-hold')
    expect(hold).toHaveAttribute('data-held', 'true')
    expect(screen.queryByTestId('stage-slide-pending-cover')).not.toBeInTheDocument()
  })

  it('remembers a play tap made while the picture is held', async () => {
    renderScreen()
    expect(screen.getByTestId('stage-hold')).toHaveAttribute('data-held', 'true')
    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    const play = vi.spyOn(video, 'play').mockImplementation(async () => {
      fireEvent.play(video)
    })
    fireEvent.click(screen.getByRole('button', { name: 'Play' }))
    expect(play).not.toHaveBeenCalled()
    await releaseHold()
    expect(play).toHaveBeenCalled()
  })

  it('hides the translated slide overlay and switches audio and transcript live when changing to sourceLocale (ja)', async () => {
    const recording = buildDemoRecording('ai-basics', 'lecture-01')
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrap = (locale: string) => (
      <QueryClientProvider client={qc}>
        <ApiProvider value={{ api: createQueryClient(api), client: api }}>
          <RecordingScreen
            lectureTitle="Lecture 1"
            recording={recording}
            selectedLocale={locale}
            captionMode="selected"
            playbackRate={1}
            searchQuery=""
            onBack={vi.fn()}
            onCaptionModeChange={vi.fn()}
            onPlaybackRateChange={vi.fn()}
            onSearchQueryChange={vi.fn()}
          />
        </ApiProvider>
      </QueryClientProvider>
    )

    const { rerender } = render(wrap('en'))
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-visible', 'true')
    await waitFor(() =>
      expect((screen.getByTestId('stage-video') as HTMLVideoElement).src).toContain('/hls/en.m3u8')
    )
    await releaseHold()
    expect(screen.getByRole('region', { name: 'Transcript' })).toHaveTextContent(
      recording.lines[0].text.en
    )

    // Switch display language to ja (sourceLocale) without reloading.
    rerender(wrap('ja'))
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-visible', 'false')
    await waitFor(() =>
      expect((screen.getByTestId('stage-video') as HTMLVideoElement).src).toContain('/hls/ja.m3u8')
    )
    await releaseHold()
    expect(screen.getByTestId('stage-slide-canvas')).toHaveAttribute('data-visible', 'false')
    expect(screen.getByRole('region', { name: 'Transcript' })).toHaveTextContent(
      recording.lines[0].text.ja
    )
  })
})
