import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@quri/ui/button'
import {
  RecordingPlayer,
  TranscriptPanel,
  activeSlidePage,
  type CaptionMode,
  type LectureRecording,
  type RecordingPlayerHandle,
  type RecordingTranscriptLine,
  type MomentRange,
  mapSourceTimeToTrack,
} from '@/features/lecture-recording'
import { useTranslation } from '@/i18n/messages'
import { RECORDING_SEEK_EVENT, type RecordingSeekDetail } from '@/lib/recording-moment-chip'

import { getContentLocaleAttributes } from '@/lib/content-locale'

export interface RecordingScreenProps {
  lectureTitle: string
  lectureTitleLocale?: string
  recording: LectureRecording
  selectedLocale: string
  captionMode: CaptionMode
  playbackRate: number
  searchQuery: string
  onBack: () => void
  onCaptionModeChange: (mode: CaptionMode) => void
  onPlaybackRateChange: (rate: number) => void
  onSearchQueryChange: (query: string) => void
  /** Moment on the recording timeline to open at, from a link such as ?t=1692.84 */
  startAt?: number | null
  /** Optional end of the moment range, from a link such as ?t=760&end=805 */
  endAt?: number | null
  /** Changes whenever the link's time changes, so following another link seeks again */
  startAtKey?: string | null
}

/** 講義録画のビュー（デスクトップでは左に 16:9 のビデオ、右に文字起こし。狭い画面では文字起こしを下に表示）。 */
export function RecordingScreen({
  lectureTitle,
  lectureTitleLocale,
  recording,
  selectedLocale,
  captionMode,
  playbackRate,
  searchQuery,
  onBack,
  onCaptionModeChange,
  onPlaybackRateChange,
  onSearchQueryChange,
  startAt = null,
  endAt = null,
  startAtKey = null,
}: RecordingScreenProps) {
  const t = useTranslation()
  const playerRef = useRef<RecordingPlayerHandle>(null)
  const [currentTime, setCurrentTime] = useState(() =>
    startAt !== null && startAt !== undefined && startAt > 0 ? startAt : 0
  )
  const [momentRange, setMomentRange] = useState<MomentRange | null>(
    startAt !== null && endAt !== null && endAt > startAt ? { start: startAt, end: endAt } : null
  )
  const appliedMomentRef = useRef<string | null>(null)

  // A time chip tapped while this recording is open seeks this player and plays it.
  useEffect(() => {
    const onSeek = (event: Event) => {
      const detail = (event as CustomEvent<RecordingSeekDetail>).detail
      if (!detail || detail.handled) return
      if (detail.path !== window.location.pathname.replace(/\/+$/, '')) return
      const player = playerRef.current
      if (!player) return
      detail.handled = true
      if (
        detail.endSeconds != null &&
        Number.isFinite(detail.endSeconds) &&
        detail.endSeconds > detail.seconds
      ) {
        setMomentRange({ start: detail.seconds, end: detail.endSeconds })
      } else {
        setMomentRange(null)
      }
      const video = document.querySelector<HTMLVideoElement>('[data-testid="stage-video"]')
      const trackDuration =
        video && Number.isFinite(video.duration) && video.duration > 0 ? video.duration : null
      player.seekTo(mapSourceTimeToTrack(detail.seconds, recording.duration, trackDuration))
      if (video) {
        void Promise.resolve(video.play()).catch(() => {
          // Playback can be refused by the browser; the play button stays available.
        })
        if (window.matchMedia?.('(max-width: 767px)').matches) {
          video.closest<HTMLElement>('[data-testid="unified-recording-stage"]')?.scrollIntoView({
            behavior: 'smooth',
            block: 'start',
          })
        }
      }
    }
    window.addEventListener(RECORDING_SEEK_EVENT, onSeek)
    return () => window.removeEventListener(RECORDING_SEEK_EVENT, onSeek)
  }, [recording.duration])
  useEffect(() => {
    if (startAt === null || startAt === undefined) {
      setMomentRange(null)
      return
    }
    const nextRange =
      endAt !== null && endAt !== undefined && endAt > startAt
        ? { start: startAt, end: endAt }
        : null
    setMomentRange(nextRange)
    const key = `${startAtKey ?? ''}|${startAt}|${endAt ?? ''}|${selectedLocale}`
    if (appliedMomentRef.current === key) return
    let tries = 0
    let timer = 0
    const apply = () => {
      const player = playerRef.current
      if (!player) {
        if (tries++ < 50) timer = window.setTimeout(apply, 100)
        return
      }
      appliedMomentRef.current = key
      const video = document.querySelector<HTMLVideoElement>('[data-testid="stage-video"]')
      const trackDuration =
        video && Number.isFinite(video.duration) && video.duration > 0 ? video.duration : null
      // Wait briefly for metadata so the time can be mapped onto the track being played
      // and seeking before HAVE_METADATA is not silently dropped by MSE/hls.js.
      if ((trackDuration === null || !video || video.readyState < 1) && tries++ < 50) {
        appliedMomentRef.current = null
        timer = window.setTimeout(apply, 100)
        return
      }
      const target = mapSourceTimeToTrack(startAt, recording.duration, trackDuration)
      player.seekTo(target)
      // Do not force playback: phones often block autoplay, and the play button stays available.
      if (video && !video.paused) video.pause()
    }
    timer = window.setTimeout(apply, 0)
    return () => window.clearTimeout(timer)
  }, [startAt, endAt, startAtKey, selectedLocale, recording.duration])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.fullscreenElement) {
        onBack()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onBack])

  const stageSlidePage = activeSlidePage(recording.slideTimeline, recording.lines, currentTime)

  const handleSeekToLine = useCallback((line: RecordingTranscriptLine) => {
    playerRef.current?.seekTo(line.start)
  }, [])

  const handleSelectSlidePage = useCallback(
    (page: number) => {
      const candidates = recording.lines.filter((line) => line.slidePage === page)
      if (candidates.length === 0) return
      const nearest = candidates.reduce((best, line) =>
        Math.abs(line.start - currentTime) < Math.abs(best.start - currentTime) ? line : best
      )
      playerRef.current?.seekTo(nearest.start)
    },
    [recording.lines, currentTime]
  )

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

      <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-3 py-4 sm:px-4 lg:max-w-[1920px] lg:flex-row lg:items-stretch lg:px-6 lg:rtl:flex-row-reverse">
        <div data-testid="recording-video-column" className="min-w-0 lg:flex-1">
          <RecordingPlayer
            ref={playerRef}
            recording={recording}
            selectedLocale={selectedLocale}
            currentTime={currentTime}
            captionMode={captionMode}
            playbackRate={playbackRate}
            activeSlidePage={stageSlidePage}
            initialStart={startAt}
            highlightRange={momentRange}
            onClearHighlightRange={() => setMomentRange(null)}
            onTimeChange={setCurrentTime}
            onCaptionModeChange={onCaptionModeChange}
            onPlaybackRateChange={onPlaybackRateChange}
          />
        </div>

        <div
          data-testid="recording-transcript-column"
          className="flex h-[55dvh] min-h-[280px] flex-col lg:relative lg:h-auto lg:w-[28%] lg:min-w-[320px] lg:min-h-0 lg:shrink-0"
        >
          <div className="flex min-h-0 flex-1 flex-col lg:absolute lg:inset-0">
            <TranscriptPanel
              lines={recording.lines}
              selectedLocale={selectedLocale}
              sourceLocale={recording.sourceLocale}
              currentTime={currentTime}
              highlightRange={momentRange}
              searchQuery={searchQuery}
              onSearchQueryChange={onSearchQueryChange}
              onSeekToLine={handleSeekToLine}
              onSelectSlidePage={handleSelectSlidePage}
            />
          </div>
        </div>
      </main>
    </div>
  )
}
