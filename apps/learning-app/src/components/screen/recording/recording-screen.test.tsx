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
})
