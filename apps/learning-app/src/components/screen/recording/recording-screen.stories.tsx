import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import createQueryClient from 'openapi-react-query'
import { ApiProvider } from '@/lib/api-context'
import { api } from '@/lib/api'
import { RecordingScreen } from './recording-screen'
import { buildDemoRecording } from '@/mocks/handlers/recordings'
import type { CaptionMode } from '@/features/lecture-recording'

const meta: Meta<typeof RecordingScreen> = {
  title: 'Screens/RecordingScreen',
  component: RecordingScreen,
  parameters: { layout: 'fullscreen' },
}

export default meta
type Story = StoryObj<typeof RecordingScreen>

function InteractiveRecordingStory({ initialLocale }: { initialLocale: string }) {
  const recording = buildDemoRecording('ai-basics', 'lecture-01')
  const selectedLocale = initialLocale
  const [captionMode, setCaptionMode] = useState<CaptionMode>('selected')
  const [playbackRate, setPlaybackRate] = useState(1)
  const [searchQuery, setSearchQuery] = useState('')

  const [queryClient] = useState(() => new QueryClient())
  return (
    <QueryClientProvider client={queryClient}>
      <ApiProvider value={{ api: createQueryClient(api), client: api }}>
        <RecordingScreen
          lectureTitle="Lecture 1: Multimodal Retrieval-Augmented Generation"
          recording={recording}
          selectedLocale={selectedLocale}
          captionMode={captionMode}
          playbackRate={playbackRate}
          searchQuery={searchQuery}
          onBack={() => undefined}
          onCaptionModeChange={setCaptionMode}
          onPlaybackRateChange={setPlaybackRate}
          onSearchQueryChange={setSearchQuery}
        />
      </ApiProvider>
    </QueryClientProvider>
  )
}

export const EnglishDefault: Story = {
  render: () => <InteractiveRecordingStory initialLocale="en" />,
}

export const ArabicRtl: Story = {
  render: () => <InteractiveRecordingStory initialLocale="ar" />,
}

export const JapaneseOriginal: Story = {
  render: () => <InteractiveRecordingStory initialLocale="ja" />,
}
