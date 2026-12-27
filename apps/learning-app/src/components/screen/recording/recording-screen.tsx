import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@quri/ui/button'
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

/** 講義録画の統合ビュー（既定は全幅の 16:9 ビデオステージ＋下に文字起こし、「スライドを比較」で並列表示を開く）。 */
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
  const playerRef = useRef<RecordingPlayerHandle>(null)
  const [currentTime, setCurrentTime] = useState(0)
  const [manualSlidePage, setManualSlidePage] = useState(1)

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.fullscreenElement) {
        onBack()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onBack])

  const syncedSlidePage = activeSlidePage(recording.slideTimeline, recording.lines, currentTime)
  // ステージ用: 追従中は null（スライドなし区間）をそのまま渡し、元動画を見せる
  const stageSlidePage = followSlides ? syncedSlidePage : manualSlidePage
  // 比較ペイン用: スライドなし区間では直前のページを保持
  const compareSlidePage = followSlides ? (syncedSlidePage ?? manualSlidePage) : manualSlidePage

  const slideDocs = recording.slides?.documents ?? {}
  const canCompareSlides =
    Boolean(slideDocs[recording.sourceLocale]) &&
    Object.keys(slideDocs).some((code) => code !== recording.sourceLocale)
  const compareOpen = slideViewMode === 'side-by-side' && canCompareSlides

  const handleSeekToLine = useCallback((line: RecordingTranscriptLine) => {
    playerRef.current?.seekTo(line.start)
    if (line.slidePage !== null) {
      setManualSlidePage(line.slidePage)
    }
  }, [])

  return (
    <div className="flex min-h-dvh flex-col bg-background">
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

      <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-3 py-4 sm:px-4">
        <RecordingPlayer
          ref={playerRef}
          recording={recording}
          selectedLocale={selectedLocale}
          selectedSlideLocale={selectedSlideLocale}
          currentTime={currentTime}
          captionMode={captionMode}
          playbackRate={playbackRate}
          activeSlidePage={stageSlidePage}
          compareOpen={compareOpen}
          canCompareSlides={canCompareSlides}
          onTimeChange={setCurrentTime}
          onSelectLocale={onSelectLocale}
          onCaptionModeChange={onCaptionModeChange}
          onPlaybackRateChange={onPlaybackRateChange}
          onToggleCompare={() => onSlideViewModeChange(compareOpen ? 'single' : 'side-by-side')}
        />

        {compareOpen && (
          <div data-testid="recording-compare-slides" className="h-[60dvh] min-h-[320px]">
            <SlidePane
              slides={recording.slides}
              selectedSlideLocale={selectedSlideLocale}
              sourceLocale={recording.sourceLocale}
              currentPage={compareSlidePage}
              followSlides={followSlides}
              slideViewMode="side-by-side"
              onSelectSlideLocale={onSelectSlideLocale}
              onToggleFollowSlides={onToggleFollowSlides}
              onSlideViewModeChange={onSlideViewModeChange}
              onPageChange={setManualSlidePage}
            />
          </div>
        )}

        <div className="flex h-[55dvh] min-h-[280px] flex-col">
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
      </main>
    </div>
  )
}
