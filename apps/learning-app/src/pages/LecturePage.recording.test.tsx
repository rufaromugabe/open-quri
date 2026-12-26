import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import LecturePage from './LecturePage'
import { TestApiProvider } from '@/test/api-test-utils'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'

const mockApiGet = vi.fn()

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
