import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import createQueryClient from 'openapi-react-query'
import { ApiProvider } from '@/lib/api-context'
import { api } from '@/lib/api'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'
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
  })

  it('lists all 6 locales in playback switcher and supports switching & opening slide comparison', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')
    const onSelectLocale = vi.fn()
    const onSlideViewModeChange = vi.fn()
    const onBack = vi.fn()

    renderWithProviders(
      <RecordingScreen
        lectureTitle="Lecture 1: Multimodal RAG"
        recording={demo}
        selectedLocale="en"
        selectedSlideLocale="en"
        captionMode="selected"
        playbackRate={1}
        followSlides={true}
        slideViewMode="single"
        showSourceInline={false}
        searchQuery=""
        onBack={onBack}
        onSelectLocale={onSelectLocale}
        onSelectSlideLocale={vi.fn()}
        onCaptionModeChange={vi.fn()}
        onPlaybackRateChange={vi.fn()}
        onToggleFollowSlides={vi.fn()}
        onSlideViewModeChange={onSlideViewModeChange}
        onToggleShowSourceInline={vi.fn()}
        onSearchQueryChange={vi.fn()}
      />
    )

    const langSelect = screen.getByLabelText('Playback language') as HTMLSelectElement
    expect(langSelect.options.length).toBe(6)
    fireEvent.change(langSelect, { target: { value: 'hi' } })
    expect(onSelectLocale).toHaveBeenCalledWith('hi')

    fireEvent.click(screen.getByRole('button', { name: /Compare slides/i }))
    expect(onSlideViewModeChange).toHaveBeenCalledWith('side-by-side')

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onBack).toHaveBeenCalled()
  })
})
