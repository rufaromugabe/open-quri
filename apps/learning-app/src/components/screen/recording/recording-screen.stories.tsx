import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import createQueryClient from 'openapi-react-query'
import { ApiProvider } from '@/lib/api-context'
import { api } from '@/lib/api'
import { RecordingScreen } from './recording-screen'
import { buildDemoRecording } from '@/mocks/handlers/recordings'
import type { CaptionMode, SlideViewMode } from '@/features/lecture-recording'

const meta: Meta<typeof RecordingScreen> = {
  title: 'Screens/RecordingScreen',
  component: RecordingScreen,
  parameters: { layout: 'fullscreen' },
}

export default meta
type Story = StoryObj<typeof RecordingScreen>

function InteractiveRecordingStory({
  initialLocale,
  initialSlideMode = 'single',
}: {
  initialLocale: string
  initialSlideMode?: SlideViewMode
}) {
  const recording = buildDemoRecording('ai-basics', 'lecture-01')
  const [selectedLocale, setSelectedLocale] = useState(initialLocale)
  const [selectedSlideLocale, setSelectedSlideLocale] = useState(initialLocale)
  const [captionMode, setCaptionMode] = useState<CaptionMode>('selected')
  const [playbackRate, setPlaybackRate] = useState(1)
  const [followSlides, setFollowSlides] = useState(true)
  const [slideViewMode, setSlideViewMode] = useState<SlideViewMode>(initialSlideMode)
  const [showSourceInline, setShowSourceInline] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')

  const [queryClient] = useState(() => new QueryClient())
  return (
    <QueryClientProvider client={queryClient}>
      <ApiProvider value={{ api: createQueryClient(api), client: api }}>
        <RecordingScreen
          lectureTitle="Lecture 1: Multimodal Retrieval-Augmented Generation"
          recording={recording}
          selectedLocale={selectedLocale}
          selectedSlideLocale={selectedSlideLocale}
          captionMode={captionMode}
          playbackRate={playbackRate}
          followSlides={followSlides}
          slideViewMode={slideViewMode}
          showSourceInline={showSourceInline}
          searchQuery={searchQuery}
          onBack={() => undefined}
          onSelectLocale={setSelectedLocale}
          onSelectSlideLocale={setSelectedSlideLocale}
          onCaptionModeChange={setCaptionMode}
          onPlaybackRateChange={setPlaybackRate}
          onToggleFollowSlides={setFollowSlides}
          onSlideViewModeChange={setSlideViewMode}
          onToggleShowSourceInline={setShowSourceInline}
          onSearchQueryChange={setSearchQuery}
        />
      </ApiProvider>
    </QueryClientProvider>
  )
}

export const EnglishDefault: Story = {
  render: () => <InteractiveRecordingStory initialLocale="en" />,
}

export const ArabicRtlSideBySide: Story = {
  render: () => <InteractiveRecordingStory initialLocale="ar" initialSlideMode="side-by-side" />,
}

export const JapaneseOriginal: Story = {
  render: () => <InteractiveRecordingStory initialLocale="ja" />,
}
