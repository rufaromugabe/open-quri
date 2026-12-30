import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import LecturePage from './LecturePage'
import { TestApiProvider } from '@/test/api-test-utils'
import { isMaterialCardLayoutEnabled } from '@/lib/materialCardLayoutFlag'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'

const mockApiGet = vi.fn()

vi.mock('@/lib/materialCardLayoutFlag', () => ({
  isMaterialCardLayoutEnabled: vi.fn(() => false),
}))

vi.mock('@/lib/api', () => ({
  api: {
    GET: (...args: unknown[]) => mockApiGet(...args),
  },
}))

vi.mock('@/lib/analytics', () => ({
  trackEvent: vi.fn(),
}))

vi.mock('@/features/chat/hooks/useChatStream', () => ({
  useChatStream: () => ({
    sendMessage: vi.fn().mockReturnValue('mock-token'),
    stop: vi.fn(),
    status: 'idle',
    isLoading: false,
    error: null,
  }),
}))

vi.mock('@/features/course', async () => {
  const { useMaterialDownloadQueue } =
    await import('@/features/course/hooks/useMaterialDownloadQueue')
  return { useMaterialDownloadQueue }
})

function mockResponse(data: unknown, status = 200) {
  return {
    data,
    error: undefined,
    response: new Response(null, { status, headers: { 'Content-Length': '1' } }),
  }
}

const mockCourse = {
  slug: 'llm-2026s',
  title: 'LLM course',
  start_date: '2026-04-01',
  instructor_question_enabled: false,
  quiz_disabled: true,
  instructor_question_window_days: null,
}
const mockLecture = {
  slug: 'lecture-01',
  title: 'Lecture 1',
  scheduled_at: '2026-04-08T10:00:00+09:00',
  topics: [],
  is_quiz_available: false,
}

function renderLecturePage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={queryClient}>
      <TestApiProvider>
        <MemoryRouter initialEntries={['/courses/llm-2026s/lectures/lecture-01']}>
          <Routes>
            <Route path="/courses/:courseSlug/lectures/:lectureSlug" element={<LecturePage />} />
            <Route
              path="/courses/:courseSlug/lectures/:lectureSlug/recording"
              element={<div>Built-in recording player</div>}
            />
          </Routes>
        </MemoryRouter>
      </TestApiProvider>
    </QueryClientProvider>
  )
}

describe('LecturePage recording link', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockApiGet.mockImplementation((url: string) => {
      if (url === '/v1/courses/{course_slug}') return Promise.resolve(mockResponse(mockCourse))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}')
        return Promise.resolve(mockResponse(mockLecture))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}/materials')
        return Promise.resolve(mockResponse([]))
      if (url === '/v1/threads') return Promise.resolve(mockResponse({ threads: [] }))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording') {
        const recording = buildDemoRecording('llm-2026s', 'lecture-01')
        // フランス語の吹き替え動画だけ無い録画
        const media = { ...recording.media }
        delete media.fr
        return Promise.resolve(mockResponse({ ...recording, media }))
      }
      return Promise.resolve(mockResponse(null))
    })
  })

  afterEach(() => {
    vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(false)
    vi.restoreAllMocks()
    useLocaleStore.setState({ locale: 'ja' })
  })

  it('shows the recording card without language chips when the current global language has a video', async () => {
    useLocaleStore.setState({ locale: 'en' })
    renderLecturePage()

    const openButton = await screen.findByRole('button', { name: 'Watch recording' })
    expect(openButton).toBeInTheDocument()
    expect(screen.queryByText(/Available languages/)).not.toBeInTheDocument()
    for (const label of ['日本語', 'Español', 'Français', 'العربية', 'हिन्दी']) {
      expect(screen.queryByText(label)).not.toBeInTheDocument()
    }
  })

  it('hides the recording card when the current global language has no video track', async () => {
    useLocaleStore.setState({ locale: 'fr' })
    renderLecturePage()

    await waitFor(() => {
      expect(screen.getByText('Lecture 1')).toBeInTheDocument()
    })
    await waitFor(() => {
      expect(mockApiGet).toHaveBeenCalledWith(
        '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording',
        expect.anything()
      )
    })
    // 取得完了後も、フランス語の動画が無いのでリンクは出ない
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(screen.queryByRole('button', { name: /Watch recording|Voir/ })).not.toBeInTheDocument()
    expect(
      screen.queryByRole('region', { name: /recording|enregistrement/i })
    ).not.toBeInTheDocument()
  })
})

describe('LecturePage with a recording listed in the materials', () => {
  const recordingPath = '/courses/llm-2026s/lectures/lecture-01/recording'
  const base = {
    thumbnail_url: null,
    indexing_status: 'skipped',
    document: null,
    downloadable: false,
    revised_at: '2024-01-01T00:00:00Z',
  }
  const materials = [
    {
      ...base,
      id: 'rec',
      title: 'Lecture Recording',
      document_type: 'link',
      file_type: null,
      external_url: 'https://example.com/original-recording',
    },
    {
      ...base,
      id: 'pdf',
      title: 'Lecture slides',
      document_type: 'file',
      file_type: 'pdf',
      external_url: null,
    },
    {
      ...base,
      id: 'ref',
      title: 'Reference',
      document_type: 'link',
      file_type: null,
      external_url: 'https://example.com/reference',
    },
  ]

  function setup(hasRecording = true) {
    mockApiGet.mockImplementation((url: string) => {
      if (url === '/v1/courses/{course_slug}') return Promise.resolve(mockResponse(mockCourse))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}')
        return Promise.resolve(mockResponse(mockLecture))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}/materials')
        return Promise.resolve(mockResponse(materials))
      if (url === '/v1/threads') return Promise.resolve(mockResponse({ threads: [] }))
      if (url === '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording') {
        if (!hasRecording)
          return Promise.resolve({
            data: undefined,
            error: { detail: 'Not Found' },
            response: new Response(null, { status: 404 }),
          })
        const recording = buildDemoRecording('llm-2026s', 'lecture-01')
        return Promise.resolve(
          mockResponse({
            ...recording,
            availableLocales: ['ja', 'en'],
            duration: 3600,
            media: { ja: recording.media.ja, en: recording.media.en },
          })
        )
      }
      return Promise.resolve(mockResponse(null))
    })
    return renderLecturePage()
  }

  beforeEach(() => {
    vi.clearAllMocks()
    useLocaleStore.setState({ locale: 'en' })
  })

  afterEach(() => {
    vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(false)
    vi.restoreAllMocks()
    useLocaleStore.setState({ locale: 'ja' })
  })

  it.each([
    [false, 'en'],
    [true, 'en'],
    [false, 'ja'],
    [true, 'ja'],
  ] as const)(
    'shows the recording card above the materials (layout=%s, locale=%s)',
    async (layout, locale) => {
      vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(layout)
      useLocaleStore.setState({ locale })
      const open = vi.spyOn(window, 'open').mockImplementation(() => null)
      setup()

      const link = await screen.findByRole('link', { name: 'Lecture Recording' })
      await waitFor(() => expect(link).toHaveAttribute('href', recordingPath))
      {
        const watch = await screen.findByRole('button', {
          name: locale === 'ja' ? '録画を視聴' : 'Watch recording',
        })
        const card = watch.closest('section')!
        expect(card).toHaveTextContent(/60/)
        expect(card).toHaveAttribute(
          'aria-label',
          locale === 'ja' ? '講義録画' : 'Lecture recording'
        )
        expect(card).toHaveTextContent(
          locale === 'ja'
            ? 'この講義を自分の言語で視聴できます。'
            : 'Watch this lecture in your language.'
        )
        expect(card.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
        expect(link).not.toHaveAttribute('target')
        const reference = screen.getByRole('link', { name: 'Reference' })
        expect(reference).toHaveAttribute('href', 'https://example.com/reference')
        expect(reference).toHaveAttribute('target', '_blank')
        const slides = screen.getAllByText('Lecture slides')[0]!
        expect(link.compareDocumentPosition(slides) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
        fireEvent.click(watch)
        expect(await screen.findByText('Built-in recording player')).toBeInTheDocument()
        expect(open).not.toHaveBeenCalled()
      }
    }
  )

  it.each([false, true])(
    'opens the first recording material in the same tab (layout=%s)',
    async (layout) => {
      vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(layout)
      const open = vi.spyOn(window, 'open').mockImplementation(() => null)
      setup()
      const link = await screen.findByRole('link', { name: 'Lecture Recording' })
      await waitFor(() => expect(link).toHaveAttribute('href', recordingPath))
      expect(link).not.toHaveAttribute('target')

      const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 })
      fireEvent(link, event)
      expect(event.defaultPrevented).toBe(true)
      expect(await screen.findByText('Built-in recording player')).toBeInTheDocument()
      expect(open).not.toHaveBeenCalled()
    }
  )

  it.each([
    [false, 'fr'],
    [true, 'fr'],
    [false, 'es'],
    [true, 'ar'],
    [false, 'hi'],
  ] as const)(
    'keeps the existing rule when the display language has no video (layout=%s, locale=%s)',
    async (layout, locale) => {
      vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(layout)
      useLocaleStore.setState({ locale })
      setup()
      const link = await screen.findByRole('link', { name: 'Lecture Recording' })
      await waitFor(() =>
        expect(mockApiGet).toHaveBeenCalledWith(
          '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording',
          expect.anything()
        )
      )
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(link).toHaveAttribute('href', 'https://example.com/original-recording')
      expect(link).toHaveAttribute('target', '_blank')
      expect(screen.queryByRole('region')).not.toBeInTheDocument()
    }
  )

  it.each([false, true])(
    'keeps the external recording link when there is no built-in recording (layout=%s)',
    async (layout) => {
      vi.mocked(isMaterialCardLayoutEnabled).mockReturnValue(layout)
      setup(false)
      const link = await screen.findByRole('link', { name: 'Lecture Recording' })
      await waitFor(() =>
        expect(mockApiGet).toHaveBeenCalledWith(
          '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording',
          expect.anything()
        )
      )
      await new Promise((resolve) => setTimeout(resolve, 50))
      expect(screen.queryByRole('button', { name: 'Watch recording' })).not.toBeInTheDocument()
      expect(link).toHaveAttribute('href', 'https://example.com/original-recording')
      expect(link).toHaveAttribute('target', '_blank')
    }
  )
})
