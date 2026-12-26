import { useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react'
import { Captions, Gauge, Languages, Play, Pause, Sparkles } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { Badge } from '@quri/ui/badge'
import { useTranslation } from '@/i18n/messages'
import type { CaptionMode, LectureRecording } from '../types'
import { getLocaleNativeLabel, resolveMediaTrack } from '../lib/locale'
import { captionForTime } from '../lib/transcript-sync'
import { clampSeekTime, formatTime, PLAYBACK_RATES } from '../lib/playback'

export interface RecordingPlayerHandle {
  seekTo: (time: number) => void
}

export interface RecordingPlayerProps {
  ref?: Ref<RecordingPlayerHandle>
  recording: LectureRecording
  selectedLocale: string
  currentTime: number
  captionMode: CaptionMode
  playbackRate: number
  onTimeChange: (time: number) => void
  onSelectLocale: (locale: string) => void
  onCaptionModeChange: (mode: CaptionMode) => void
  onPlaybackRateChange: (rate: number) => void
}

/** 言語切替つきの録画プレイヤー。再生位置を維持してソースを切り替え、未生成時はタイムライン操作にフォールバックする。 */
export function RecordingPlayer({
  ref,
  recording,
  selectedLocale,
  currentTime,
  captionMode,
  playbackRate,
  onTimeChange,
  onSelectLocale,
  onCaptionModeChange,
  onPlaybackRateChange,
}: RecordingPlayerProps) {
  const t = useTranslation()
  const videoRef = useRef<HTMLVideoElement>(null)
  const pendingRestoreRef = useRef<{ time: number; resume: boolean } | null>(null)
  const [failedVideoUrl, setFailedVideoUrl] = useState<string | null>(null)
  const [simPlaying, setSimPlaying] = useState(false)

  const resolvedMedia = resolveMediaTrack(recording.media, selectedLocale, recording.sourceLocale)
  const videoUrl = resolvedMedia?.track.videoUrl ?? ''
  const mediaError = !videoUrl || failedVideoUrl === videoUrl
  const isTrackMachineTranslated =
    resolvedMedia?.track.machineTranslated ??
    (resolvedMedia ? resolvedMedia.locale !== recording.sourceLocale : false)

  useImperativeHandle(
    ref,
    () => ({
      seekTo(time: number) {
        const target = clampSeekTime(time, recording.duration)
        const video = videoRef.current
        if (video && !mediaError) {
          try {
            video.currentTime = target
          } catch {
            // jsdom やメタデータ未読込時は状態更新のみ行う
          }
        }
        onTimeChange(target)
      },
    }),
    [recording.duration, mediaError, onTimeChange]
  )

  const handleSelectLocale = (nextLocale: string) => {
    if (nextLocale === selectedLocale) return
    const video = videoRef.current
    if (video && !mediaError) {
      pendingRestoreRef.current = {
        time: video.currentTime || currentTime,
        resume: !video.paused,
      }
    }
    setFailedVideoUrl(null)
    onSelectLocale(nextLocale)
  }

  useEffect(() => {
    const video = videoRef.current
    if (video) {
      video.playbackRate = playbackRate
    }
  }, [playbackRate, videoUrl])

  useEffect(() => {
    if (!mediaError || !simPlaying) return
    const id = window.setInterval(() => {
      onTimeChange(
        currentTime + 0.5 * playbackRate >= recording.duration
          ? 0
          : currentTime + 0.5 * playbackRate
      )
    }, 500)
    return () => window.clearInterval(id)
  }, [mediaError, simPlaying, currentTime, playbackRate, recording.duration, onTimeChange])

  const caption = captionForTime(
    recording.lines,
    currentTime,
    captionMode,
    selectedLocale,
    recording.sourceLocale
  )

  const handleLoadedMetadata = () => {
    const video = videoRef.current
    if (!video) return
    video.playbackRate = playbackRate
    const pending = pendingRestoreRef.current
    if (pending) {
      pendingRestoreRef.current = null
      video.currentTime = clampSeekTime(pending.time, recording.duration)
      if (pending.resume) {
        void video.play().catch(() => undefined)
      }
    }
  }

  const isSourceSelected = selectedLocale === recording.sourceLocale
  const nonSourceLocale = recording.availableLocales.find((code) => code !== recording.sourceLocale)

  return (
    <div className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-xl border border-border bg-black aspect-video">
        {!mediaError ? (
          <video
            ref={videoRef}
            key={videoUrl}
            src={videoUrl}
            controls
            playsInline
            onLoadedMetadata={handleLoadedMetadata}
            onTimeUpdate={(e) => onTimeChange(e.currentTarget.currentTime)}
            onError={() => setFailedVideoUrl(videoUrl)}
            className="size-full object-contain"
          />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-3 bg-muted/30 p-5 text-center text-foreground">
            <p className="text-sm font-medium">{t('recording_media_unavailable_title')}</p>
            <p className="max-w-md text-xs text-muted-foreground">
              {t('recording_media_unavailable_description')}
            </p>
            <div className="flex w-full max-w-md items-center gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setSimPlaying((p) => !p)}
              >
                {simPlaying ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
              </Button>
              <input
                type="range"
                min={0}
                max={Math.max(1, Math.ceil(recording.duration))}
                step={0.5}
                value={currentTime}
                aria-label={t('recording_simulated_timeline')}
                onChange={(e) => onTimeChange(Number(e.target.value))}
                className="w-full accent-primary"
              />
              <span className="text-xs font-mono tabular-nums text-muted-foreground shrink-0">
                {formatTime(currentTime)} / {formatTime(recording.duration)}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* 字幕は <video> の下の専用帯に出し、ネイティブの再生コントロール（シークバー・時間表示）を隠さない。 */}
      <div
        data-testid="recording-caption-strip"
        className="flex min-h-11 items-center justify-center rounded-lg bg-black/90 px-3 py-1.5"
      >
        {caption && (
          <span
            data-testid="recording-caption-overlay"
            lang={caption.locale}
            dir={caption.direction}
            className="max-w-full text-center text-sm font-medium leading-snug text-white"
          >
            {caption.text}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Languages className="size-3.5" />
            <span>{t('recording_language_label')}</span>
            <select
              aria-label={t('recording_language_label')}
              value={selectedLocale}
              onChange={(e) => handleSelectLocale(e.target.value)}
              className="rounded-md border border-border bg-background px-2 py-1 text-xs font-medium text-foreground"
            >
              {recording.availableLocales.map((code) => (
                <option key={code} value={code}>
                  {getLocaleNativeLabel(code)}
                </option>
              ))}
            </select>
          </label>

          {!isSourceSelected && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => handleSelectLocale(recording.sourceLocale)}
              className="h-7 px-2 text-xs"
            >
              {t('recording_compare_original')} ({getLocaleNativeLabel(recording.sourceLocale)})
            </Button>
          )}
          {isSourceSelected && nonSourceLocale && (
            <Badge variant="secondary" className="text-xs">
              {t('recording_original_badge')}
            </Badge>
          )}
          {isTrackMachineTranslated && (
            <Badge variant="outline" className="gap-1 text-xs">
              <Sparkles className="size-3" />
              {t('recording_machine_translated_badge')}
            </Badge>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Captions className="size-3.5" />
            <span>{t('recording_captions_label')}</span>
            <select
              aria-label={t('recording_captions_label')}
              value={captionMode}
              onChange={(e) => onCaptionModeChange(e.target.value as CaptionMode)}
              className="rounded-md border border-border bg-background px-2 py-1 text-xs text-foreground"
            >
              <option value="selected">{t('recording_captions_selected')}</option>
              <option value="source">{t('recording_captions_source')}</option>
              <option value="off">{t('recording_captions_off')}</option>
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Gauge className="size-3.5" />
            <span>{t('recording_speed_label')}</span>
            <select
              aria-label={t('recording_speed_label')}
              value={playbackRate}
              onChange={(e) => onPlaybackRateChange(Number(e.target.value))}
              className="rounded-md border border-border bg-background px-2 py-1 text-xs text-foreground"
            >
              {PLAYBACK_RATES.map((rate) => (
                <option key={rate} value={rate}>
                  {rate}x
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
    </div>
  )
}
