import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from '@quri/ui/resizable'
import {
  RecordingPlayer,
  TranscriptPanel,
  SlidePane,
  activeSlidePage,
  type CaptionMode,
  type LectureRecording,
  type RecordingPlayerHandle,
  type RecordingTranscriptLine,
  type SlideViewMode,
} from '@/features/lecture-recording'
import { useTranslation } from '@/i18n/messages'
import { getContentLocaleAttributes } from '@/lib/content-locale'
import { useIsDesktop } from '@/lib/useMediaQuery'

export interface RecordingScreenProps {
  lectureTitle: string
  lectureTitleLocale?: string
  recording: LectureRecording
  selectedLocale: string
  selectedSlideLocale: string
  captionMode: CaptionMode
  playbackRate: number
  followSlides: boolean
  slideViewMode: SlideViewMode
  showSourceInline: boolean
  searchQuery: string
  onBack: () => void
  onSelectLocale: (locale: string) => void
  onSelectSlideLocale: (locale: string) => void
  onCaptionModeChange: (mode: CaptionMode) => void
  onPlaybackRateChange: (rate: number) => void
  onToggleFollowSlides: (follow: boolean) => void
  onSlideViewModeChange: (mode: SlideViewMode) => void
  onToggleShowSourceInline: (show: boolean) => void
  onSearchQueryChange: (query: string) => void
}

/** 講義録画の全画面スプリットビュー。左に動画＋対訳文字起こし、右にスライド PDF を並べる。 */
export function RecordingScreen({
  lectureTitle,
  lectureTitleLocale,
  recording,
  selectedLocale,
  selectedSlideLocale,
  captionMode,
  playbackRate,
  followSlides,
  slideViewMode,
  showSourceInline,
  searchQuery,
  onBack,
  onSelectLocale,
  onSelectSlideLocale,
  onCaptionModeChange,
  onPlaybackRateChange,
  onToggleFollowSlides,
  onSlideViewModeChange,
  onToggleShowSourceInline,
  onSearchQueryChange,
}: RecordingScreenProps) {
  const t = useTranslation()
  const isDesktop = useIsDesktop()
  const playerRef = useRef<RecordingPlayerHandle>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [manualSlidePage, setManualSlidePage] = useState(1)

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        onBack()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onBack])

  const syncedSlidePage = activeSlidePage(recording.slideTimeline, recording.lines, currentTime)
  const currentSlidePage = followSlides ? (syncedSlidePage ?? manualSlidePage) : manualSlidePage

  const handleSeekToLine = useCallback((line: RecordingTranscriptLine) => {
    playerRef.current?.seekTo(line.start)
    if (line.slidePage !== null) {
      setManualSlidePage(line.slidePage)
    }
  }, [])

  const leftPane = (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3 overflow-hidden">
      <RecordingPlayer
        ref={playerRef}
        recording={recording}
        selectedLocale={selectedLocale}
        currentTime={currentTime}
        captionMode={captionMode}
        playbackRate={playbackRate}
        onTimeChange={setCurrentTime}
        onSelectLocale={onSelectLocale}
        onCaptionModeChange={onCaptionModeChange}
        onPlaybackRateChange={onPlaybackRateChange}
      />
      <TranscriptPanel
        lines={recording.lines}
        selectedLocale={selectedLocale}
        sourceLocale={recording.sourceLocale}
        currentTime={currentTime}
        showSourceInline={showSourceInline}
        searchQuery={searchQuery}
        onToggleShowSourceInline={onToggleShowSourceInline}
        onSearchQueryChange={onSearchQueryChange}
        onSeekToLine={handleSeekToLine}
        onSelectSlidePage={setManualSlidePage}
      />
    </div>
  )

  const rightPane = (
    <div className="h-full min-h-0 p-3 overflow-hidden">
      <SlidePane
        slides={recording.slides}
        selectedSlideLocale={selectedSlideLocale}
        sourceLocale={recording.sourceLocale}
        currentPage={currentSlidePage}
        followSlides={followSlides}
        slideViewMode={slideViewMode}
        onSelectSlideLocale={onSelectSlideLocale}
        onToggleFollowSlides={onToggleFollowSlides}
        onSlideViewModeChange={onSlideViewModeChange}
        onPageChange={setManualSlidePage}
      />
    </div>
  )

  return (
    <div className="flex h-dvh flex-col bg-background overflow-hidden">
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-3">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onBack}
            className="gap-1.5 shrink-0"
          >
            <ArrowLeft className="size-4 rtl:rotate-180" />
            {t('recording_back_to_lecture')}
          </Button>
          <h1
            className="truncate text-sm font-semibold text-foreground"
            {...getContentLocaleAttributes(lectureTitleLocale)}
          >
            {lectureTitle}
          </h1>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-hidden">
        {isDesktop ? (
          <ResizablePanelGroup orientation="horizontal">
            <ResizablePanel defaultSize={52} minSize={32}>
              {leftPane}
            </ResizablePanel>
            <ResizableHandle withHandle />
            <ResizablePanel defaultSize={48} minSize={28}>
              {rightPane}
            </ResizablePanel>
          </ResizablePanelGroup>
        ) : (
          <div className="flex h-full flex-col overflow-y-auto">
            <div className="min-h-[65dvh] shrink-0">{leftPane}</div>
            <div className="min-h-[55dvh] shrink-0">{rightPane}</div>
          </div>
        )}
      </div>
    </div>
  )
}
