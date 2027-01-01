import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import createQueryClient from 'openapi-react-query'
import { ApiProvider } from '@/lib/api-context'
import { api } from '@/lib/api'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'
import { RECORDING_SEEK_EVENT, type RecordingSeekDetail } from '@/lib/recording-moment-chip'
import { RecordingScreen } from './recording-screen'

vi.mock('@quri/material-viewer', () => ({
  PdfViewer: ({ url }: { url: string }) => <div data-testid="mock-pdf-viewer">{url}</div>,
}))

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ApiProvider value={{ api: createQueryClient(api), client: api }}>{ui}</ApiProvider>
    </QueryClientProvider>
  )
}

describe('RecordingScreen', () => {
  beforeEach(() => {
    useLocaleStore.setState({ locale: 'en' })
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
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('has no player language selectors', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')
    const onBack = vi.fn()

    renderWithProviders(
      <RecordingScreen
        lectureTitle="Lecture 1: Multimodal RAG"
        recording={demo}
        selectedLocale="en"
        captionMode="selected"
        playbackRate={1}
        searchQuery=""
        onBack={onBack}
        onCaptionModeChange={vi.fn()}
        onPlaybackRateChange={vi.fn()}
        onSearchQueryChange={vi.fn()}
      />
    )

    expect(screen.queryByLabelText('Playback language')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Slide language')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Show original.*\(/ })).not.toBeInTheDocument()

    expect(screen.queryByRole('button', { name: /compare/i })).not.toBeInTheDocument()

    const stage = screen.getByTestId('unified-recording-stage')
    const transcript = screen.getByRole('region', { name: 'Transcript' })
    expect(
      stage.compareDocumentPosition(transcript) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onBack).toHaveBeenCalled()
  })

  it('shades the seek bar, highlights transcript lines, pauses at end, and clears range on Play on', async () => {
    const base = buildDemoRecording('ai-basics', 'lecture-01')
    const demo = {
      ...base,
      slides: undefined,
      slideTimeline: [],
      lines: base.lines.map((l) => ({ ...l, slidePage: null })),
    }
    const first = demo.lines[0]
    const second = demo.lines[1]
    const endAt = second.end

    const { container } = renderWithProviders(
      <RecordingScreen
        lectureTitle="Lecture 1: Multimodal RAG"
        recording={demo}
        selectedLocale="en"
        captionMode="selected"
        playbackRate={1}
        searchQuery=""
        startAt={first.start}
        endAt={endAt}
        startAtKey={`${first.start}|${endAt}`}
        onBack={vi.fn()}
        onCaptionModeChange={vi.fn()}
        onPlaybackRateChange={vi.fn()}
        onSearchQueryChange={vi.fn()}
      />
    )

    expect(screen.getByTestId('stage-range-highlight')).toBeInTheDocument()
    const inRangeRows = container.querySelectorAll('[data-in-range="true"]')
    expect(inRangeRows.length).toBeGreaterThanOrEqual(2)

    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    Object.defineProperty(video, 'readyState', { value: 4, configurable: true })
    await waitFor(() =>
      expect(screen.getByTestId('stage-hold')).toHaveAttribute('data-held', 'false')
    )
    const pauseSpy = vi.spyOn(video, 'pause').mockImplementation(() => {})
    const playSpy = vi.spyOn(video, 'play').mockResolvedValue(undefined)
    Object.defineProperty(video, 'paused', { value: false, configurable: true })
    Object.defineProperty(video, 'currentTime', {
      value: endAt + 0.1,
      writable: true,
      configurable: true,
    })

    fireEvent.timeUpdate(video)

    expect(pauseSpy).toHaveBeenCalled()
    const playOnBtn = screen.getByTestId('recording-play-on')
    expect(playOnBtn).toHaveTextContent('Play on')

    fireEvent.click(playOnBtn)
    expect(screen.queryByTestId('stage-range-highlight')).not.toBeInTheDocument()
    expect(container.querySelectorAll('[data-in-range="true"]').length).toBe(0)
    expect(playSpy).toHaveBeenCalled()
  })

  it('applies range highlight on same-page chip click without reloading', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')
    window.history.replaceState(null, '', '/courses/ai-basics/lectures/lecture-01/recording')

    const { container } = renderWithProviders(
      <RecordingScreen
        lectureTitle="Lecture 1: Multimodal RAG"
        recording={demo}
        selectedLocale="en"
        captionMode="selected"
        playbackRate={1}
        searchQuery=""
        onBack={vi.fn()}
        onCaptionModeChange={vi.fn()}
        onPlaybackRateChange={vi.fn()}
        onSearchQueryChange={vi.fn()}
      />
    )

    expect(screen.queryByTestId('stage-range-highlight')).not.toBeInTheDocument()

    const detail: RecordingSeekDetail = {
      path: '/courses/ai-basics/lectures/lecture-01/recording',
      seconds: demo.lines[0].start,
      endSeconds: demo.lines[1].end,
      handled: false,
    }
    act(() => {
      window.dispatchEvent(new CustomEvent(RECORDING_SEEK_EVENT, { detail }))
    })

    expect(detail.handled).toBe(true)
    expect(screen.getByTestId('stage-range-highlight')).toBeInTheDocument()
    expect(container.querySelectorAll('[data-in-range="true"]').length).toBeGreaterThanOrEqual(2)
  })

  it('loads at the requested start time and releases hold when metadata arrives after an early seek', async () => {
    const base = buildDemoRecording('ai-basics', 'lecture-01')
    const demo = {
      ...base,
      slides: undefined,
      slideTimeline: [],
      lines: base.lines.map((l) => ({ ...l, slidePage: null })),
    }
    const targetStart = demo.lines[2].start
    const targetEnd = demo.lines[3].end

    renderWithProviders(
      <RecordingScreen
        lectureTitle="Lecture 1: Multimodal RAG"
        recording={demo}
        selectedLocale="en"
        captionMode="selected"
        playbackRate={1}
        searchQuery=""
        startAt={targetStart}
        endAt={targetEnd}
        startAtKey={`${targetStart}|${targetEnd}`}
        onBack={vi.fn()}
        onCaptionModeChange={vi.fn()}
        onPlaybackRateChange={vi.fn()}
        onSearchQueryChange={vi.fn()}
      />
    )

    const video = screen.getByTestId('stage-video') as HTMLVideoElement
    // Native HLS receives the #t= fragment directly from initialStart.
    await waitFor(() => expect(video.src).toContain(`#t=${targetStart.toFixed(3)}`))

    // Simulate a seek arriving while readyState is still 0, then metadata loading at t=0.
    let currentTimeValue = 0
    let readyStateValue = 0
    Object.defineProperty(video, 'readyState', {
      get: () => readyStateValue,
      configurable: true,
    })
    Object.defineProperty(video, 'duration', {
      value: demo.duration,
      configurable: true,
    })
    Object.defineProperty(video, 'currentTime', {
      get: () => currentTimeValue,
      set: (v: number) => {
        // Browsers ignore currentTime assignment before HAVE_METADATA.
        if (readyStateValue >= 1) currentTimeValue = v
      },
      configurable: true,
    })

    // Metadata arrives with currentTime still at 0; player must seek to targetStart and release hold.
    readyStateValue = 4
    fireEvent.loadedMetadata(video)

    await waitFor(() =>
      expect(screen.getByTestId('stage-hold')).toHaveAttribute('data-held', 'false')
    )
    expect(Math.abs(currentTimeValue - targetStart)).toBeLessThan(0.5)
  })
})
