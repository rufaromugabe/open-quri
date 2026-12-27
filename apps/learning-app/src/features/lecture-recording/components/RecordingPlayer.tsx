import {
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type Ref,
} from 'react'
import { Columns2, Gauge, Maximize, Minimize, Pause, Play, Volume2, VolumeX } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { useTranslation } from '@/i18n/messages'
import type { CaptionMode, LectureRecording } from '../types'
import { getLocaleNativeLabel, resolveMediaTrack, resolveSlideDocument } from '../lib/locale'
import { captionForTime } from '../lib/transcript-sync'
import { clampSeekTime, formatTime, PLAYBACK_RATES } from '../lib/playback'
import { useResolvedPdfUrl } from '../lib/use-resolved-pdf-url'
import { getCachedSlidePage, renderSlidePage } from '../lib/pdf-page-cache'

export interface RecordingPlayerHandle {
  seekTo: (time: number) => void
}

export interface RecordingPlayerProps {
  ref?: Ref<RecordingPlayerHandle>
  recording: LectureRecording
  selectedLocale: string
  /** ステージに描くスライド PDF の言語（通常は再生言語と同じ） */
  selectedSlideLocale: string
  currentTime: number
  captionMode: CaptionMode
  playbackRate: number
  /** 現在表示すべきスライドページ（1 始まり）。null はスライドなし区間で元動画をそのまま見せる */
  activeSlidePage: number | null
  compareOpen: boolean
  canCompareSlides: boolean
  onTimeChange: (time: number) => void
  onSelectLocale: (locale: string) => void
  onCaptionModeChange: (mode: CaptionMode) => void
  onPlaybackRateChange: (rate: number) => void
  onToggleCompare: () => void
}

const CONTROLS_HIDE_DELAY_MS = 2500
const MAX_RENDER_WIDTH = 3840

type VideoWithFrameCallback = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: () => void) => number
  cancelVideoFrameCallback?: (handle: number) => void
}

interface NormalizedRect {
  x: number
  y: number
  width: number
  height: number
}

interface ContentRect {
  left: number
  top: number
  width: number
  height: number
}

const FULL_FRAME: NormalizedRect = { x: 0, y: 0, width: 1, height: 1 }

function rectsOverlap(a: NormalizedRect, b: NormalizedRect): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

/** 正規化矩形を、ステージ内で object-contain された映像の実表示領域に合わせて CSS 配置へ変換する。 */
function rectStyle(rect: NormalizedRect, content: ContentRect): CSSProperties {
  return {
    left: content.left + rect.x * content.width,
    top: content.top + rect.y * content.height,
    width: rect.width * content.width,
    height: rect.height * content.height,
  }
}

/** モバイルの全画面を横向きにする。非対応ブラウザ（デスクトップ / iOS）では何もしない。 */
function lockLandscape() {
  try {
    const orientation = screen.orientation as
      | (ScreenOrientation & { lock?: (o: string) => Promise<void> })
      | undefined
    void orientation?.lock?.('landscape')?.catch(() => undefined)
  } catch {
    // 向きの固定に対応していない環境
  }
}

function unlockOrientation() {
  try {
    ;(screen.orientation as (ScreenOrientation & { unlock?: () => void }) | undefined)?.unlock?.()
  } catch {
    // 向きの固定に対応していない環境
  }
}

/** 端末の画素密度（上限 4）。 */
function canvasDpr() {
  return Math.min(window.devicePixelRatio || 1, 4)
}

/** 表示キャンバス全体へ、キャッシュ済みスライドを 1 回の drawImage で描く（キャンバス自体をスライド矩形に配置する）。 */
function paintSlide(
  display: HTMLCanvasElement,
  source: HTMLCanvasElement,
  fallbackWidth: number,
  fallbackHeight: number
) {
  // レイアウト前の clientWidth 0 では既定の 300x150 に落とさず、ステージ寸法から求めた大きさで描く
  const cssW = display.clientWidth || fallbackWidth
  const cssH = display.clientHeight || fallbackHeight
  if (cssW <= 0 || cssH <= 0) return false
  const dpr = canvasDpr()
  const w = Math.max(1, Math.round(cssW * dpr))
  const h = Math.max(1, Math.round(cssH * dpr))
  if (display.width !== w || display.height !== h) {
    display.width = w
    display.height = h
  }
  const ctx = display.getContext('2d')
  if (!ctx) return
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, w, h)
  return true
}

export function RecordingPlayer({
  ref,
  recording,
  selectedLocale,
  selectedSlideLocale,
  currentTime,
  captionMode,
  playbackRate,
  activeSlidePage,
  compareOpen,
  canCompareSlides,
  onTimeChange,
  onSelectLocale,
  onCaptionModeChange,
  onPlaybackRateChange,
  onToggleCompare,
}: RecordingPlayerProps) {
  const t = useTranslation()
  const stageRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const slideCanvasRef = useRef<HTMLCanvasElement>(null)
  const pipCanvasRef = useRef<HTMLCanvasElement>(null)
  const controlsRef = useRef<HTMLDivElement>(null)
  const pendingRestoreRef = useRef<{ time: number; resume: boolean } | null>(null)
  const hideTimerRef = useRef<number | null>(null)
  const paintedRef = useRef<{ url: string; page: number; width: number } | null>(null)

  const [failedVideoUrl, setFailedVideoUrl] = useState<string | null>(null)
  const [simPlaying, setSimPlaying] = useState(false)
  const [isPlaying, setIsPlaying] = useState(false)
  const [muted, setMuted] = useState(false)
  const [volume, setVolume] = useState(1)
  const [mediaDuration, setMediaDuration] = useState<number | null>(null)
  const [videoAspect, setVideoAspect] = useState(16 / 9)
  const [controlsVisible, setControlsVisible] = useState(true)
  const [controlsHovered, setControlsHovered] = useState(false)
  const [controlsFocused, setControlsFocused] = useState(false)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [pulse, setPulse] = useState<{ id: number; playing: boolean } | null>(null)
  const [stageSize, setStageSize] = useState({ width: 0, height: 0 })
  const [paintedSlide, setPaintedSlide] = useState(false)
  const [failedPdfUrl, setFailedPdfUrl] = useState<string | null>(null)
  const [pipFailed, setPipFailed] = useState(false)
  const [hoverPreview, setHoverPreview] = useState<{ x: number; time: number } | null>(null)
  const [scrubbing, setScrubbing] = useState(false)

  const resolvedMedia = resolveMediaTrack(recording.media, selectedLocale, recording.sourceLocale)
  const videoUrl = resolvedMedia?.track.videoUrl ?? ''
  const mediaError = !videoUrl || failedVideoUrl === videoUrl
  const duration =
    mediaDuration && Number.isFinite(mediaDuration) && mediaDuration > 0
      ? mediaDuration
      : recording.duration

  const slideDoc = resolveSlideDocument(
    recording.slides?.documents ?? {},
    selectedSlideLocale,
    recording.sourceLocale
  )
  const pdfUrl = useResolvedPdfUrl(slideDoc?.documentRef ?? null)
  const pdfUsable = pdfUrl !== null && failedPdfUrl !== pdfUrl

  // スライド描画の目標幅（デバイスピクセル、上限あり）
  const renderWidth = Math.min(
    MAX_RENDER_WIDTH,
    Math.max(1920, Math.round(stageSize.width * Math.min(window.devicePixelRatio || 1, 3)))
  )

  const slideWanted = pdfUsable && activeSlidePage !== null
  const slideVisible = slideWanted && paintedSlide

  // ---- imperative seek ----
  const seekTo = useCallback(
    (time: number) => {
      const target = clampSeekTime(time, duration)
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
    [duration, mediaError, onTimeChange]
  )

  useImperativeHandle(ref, () => ({ seekTo }), [seekTo])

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
    if (video) video.playbackRate = playbackRate
  }, [playbackRate, videoUrl])

  // 動画が無い場合の疑似タイムライン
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

  const handleLoadedMetadata = () => {
    const video = videoRef.current
    if (!video) return
    video.playbackRate = playbackRate
    video.muted = muted
    video.volume = volume
    if (Number.isFinite(video.duration) && video.duration > 0) setMediaDuration(video.duration)
    if (video.videoWidth && video.videoHeight) setVideoAspect(video.videoWidth / video.videoHeight)
    const pending = pendingRestoreRef.current
    if (pending) {
      pendingRestoreRef.current = null
      video.currentTime = clampSeekTime(pending.time, recording.duration)
      if (pending.resume) void video.play().catch(() => undefined)
    }
  }

  // ステージ寸法の監視
  useEffect(() => {
    const stage = stageRef.current
    if (!stage) return
    const update = () => {
      const rect = stage.getBoundingClientRect()
      setStageSize((prev) =>
        prev.width === rect.width && prev.height === rect.height
          ? prev
          : { width: rect.width, height: rect.height }
      )
    }
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-initialize-state -- レイアウト確定後の実寸はマウント後にしか測れない
    update()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(update)
    ro.observe(stage)
    return () => ro.disconnect()
  }, [])

  // ---- Layer 2: スライド描画とプリフェッチ ----
  const slideRegion: NormalizedRect = recording.slideRegion ?? FULL_FRAME
  const sizeKey = [
    stageSize.width,
    stageSize.height,
    slideRegion.x,
    slideRegion.y,
    slideRegion.width,
    slideRegion.height,
  ].join(':')
  useEffect(() => {
    if (!pdfUrl || !pdfUsable || stageSize.width === 0) return
    const display = slideCanvasRef.current
    if (!display) return
    let cancelled = false

    const repaintCurrent = () => {
      if (activeSlidePage === null) return
      const cached = getCachedSlidePage(pdfUrl, activeSlidePage, renderWidth)
      if (!cached) return
      const painted = paintedRef.current
      if (
        painted &&
        painted.url === pdfUrl &&
        painted.page === activeSlidePage &&
        painted.width === renderWidth &&
        display.dataset.size === sizeKey
      ) {
        return
      }
      const paintedOk = paintSlide(
        display,
        cached,
        contentRectRef.current.width * slideRegion.width,
        contentRectRef.current.height * slideRegion.height
      )
      if (!paintedOk) return
      display.dataset.size = sizeKey
      paintedRef.current = { url: pdfUrl, page: activeSlidePage, width: renderWidth }
      setPaintedSlide(true)
    }

    if (activeSlidePage !== null) {
      const cached = getCachedSlidePage(pdfUrl, activeSlidePage, renderWidth)
      if (cached) {
        repaintCurrent()
      } else {
        renderSlidePage(pdfUrl, activeSlidePage, renderWidth)
          .then(() => {
            if (!cancelled) repaintCurrent()
          })
          .catch(() => {
            if (!cancelled) setFailedPdfUrl(pdfUrl)
          })
      }

      // 隣接ページと次のスライドキューのページを先読み
      const upcoming = recording.slideTimeline
        .filter((seg) => seg.start > currentTime)
        .slice(0, 2)
        .map((seg) => seg.page)
      const prefetch = new Set<number>([activeSlidePage - 1, activeSlidePage + 1, ...upcoming])
      prefetch.delete(activeSlidePage)
      for (const p of prefetch) {
        if (p < 1) continue
        if (getCachedSlidePage(pdfUrl, p, renderWidth)) continue
        renderSlidePage(pdfUrl, p, renderWidth).catch(() => undefined)
      }
    }
    return () => {
      cancelled = true
    }
    // currentTime は先読み対象の更新にのみ使う
    // eslint-disable-next-line react-hooks/exhaustive-deps -- currentTime は先読み対象の更新にのみ使う
  }, [pdfUrl, pdfUsable, activeSlidePage, renderWidth, stageSize.width, stageSize.height, sizeKey])

  // ---- Layer 3: 話者 PiP ----
  const speakerBox = recording.speakerBox ?? null
  // 話者枠がスライド矩形の外なら（スライド横に話者が並ぶ形式）元動画の話者がそのまま見えるので重ねない
  const speakerOverlapsSlide = Boolean(speakerBox) && rectsOverlap(speakerBox!, slideRegion)
  const pipActive = speakerOverlapsSlide && slideVisible && !mediaError && !pipFailed

  useEffect(() => {
    if (!pipActive || !speakerBox) return
    const video = videoRef.current as VideoWithFrameCallback | null
    const canvas = pipCanvasRef.current
    if (!video || !canvas) return
    let stopped = false
    let handle = 0
    const useVfc = typeof video.requestVideoFrameCallback === 'function'

    const draw = () => {
      if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) return
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      const dpr = canvasDpr()
      const cssW = canvas.clientWidth || contentRectRef.current.width * speakerBox.width
      const cssH = canvas.clientHeight || contentRectRef.current.height * speakerBox.height
      if (cssW <= 0 || cssH <= 0) return
      const w = Math.max(1, Math.round(cssW * dpr))
      const h = Math.max(1, Math.round(cssH * dpr))
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w
        canvas.height = h
      }
      const vw = video.videoWidth
      const vh = video.videoHeight
      ctx.imageSmoothingEnabled = true
      ctx.imageSmoothingQuality = 'high'
      try {
        ctx.drawImage(
          video,
          speakerBox.x * vw,
          speakerBox.y * vh,
          speakerBox.width * vw,
          speakerBox.height * vh,
          0,
          0,
          w,
          h
        )
      } catch {
        // canvas が汚染されている等で読み出せない環境では PiP を隠す
        queueMicrotask(() => setPipFailed(true))
      }
    }

    const loop = () => {
      if (stopped) return
      draw()
      schedule()
    }
    const schedule = () => {
      if (stopped) return
      handle = useVfc ? video.requestVideoFrameCallback!(loop) : window.requestAnimationFrame(loop)
    }
    draw()
    schedule()
    return () => {
      stopped = true
      if (useVfc && video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(handle)
      else window.cancelAnimationFrame(handle)
    }
  }, [pipActive, speakerBox, videoUrl])

  // ---- controls auto-hide ----
  const playing = mediaError ? simPlaying : isPlaying
  const keepControls = !playing || controlsHovered || controlsFocused || scrubbing

  const scheduleHide = useCallback(() => {
    if (hideTimerRef.current !== null) window.clearTimeout(hideTimerRef.current)
    hideTimerRef.current = window.setTimeout(() => {
      setControlsVisible(false)
      hideTimerRef.current = null
    }, CONTROLS_HIDE_DELAY_MS)
  }, [])

  const revealControls = useCallback(() => {
    setControlsVisible(true)
    scheduleHide()
  }, [scheduleHide])

  useEffect(() => {
    if (keepControls) {
      if (hideTimerRef.current !== null) window.clearTimeout(hideTimerRef.current)
      hideTimerRef.current = null
      setControlsVisible(true)
      return
    }
    scheduleHide()
    return () => {
      if (hideTimerRef.current !== null) window.clearTimeout(hideTimerRef.current)
    }
  }, [keepControls, scheduleHide])

  const showControls = controlsVisible || keepControls

  // ---- playback actions ----
  const togglePlay = useCallback(() => {
    if (mediaError) {
      setSimPlaying((p) => !p)
      setPulse({ id: Date.now(), playing: !simPlaying })
      return
    }
    const video = videoRef.current
    if (!video) return
    if (!isPlaying || video.ended) {
      void Promise.resolve(video.play()).catch(() => undefined)
      setPulse({ id: Date.now(), playing: true })
    } else {
      video.pause()
      setPulse({ id: Date.now(), playing: false })
    }
  }, [mediaError, simPlaying, isPlaying])

  const toggleMute = useCallback(() => {
    const video = videoRef.current
    const next = !(video ? video.muted : muted)
    if (video) video.muted = next
    setMuted(next)
  }, [muted])

  const changeVolume = (value: number) => {
    const v = Math.min(1, Math.max(0, value))
    const video = videoRef.current
    if (video) {
      video.volume = v
      video.muted = v === 0
    }
    setVolume(v)
    setMuted(v === 0)
  }

  const toggleCaptions = () => {
    onCaptionModeChange(captionMode === 'off' ? 'selected' : 'off')
  }

  const toggleFullscreen = useCallback(() => {
    const stage = stageRef.current
    if (!stage) return
    if (document.fullscreenElement) {
      void document.exitFullscreen?.().catch(() => undefined)
    } else {
      void Promise.resolve(stage.requestFullscreen?.())
        .then(() => lockLandscape())
        .catch(() => undefined)
    }
  }, [])

  useEffect(() => {
    const onFs = () => {
      const active = document.fullscreenElement === stageRef.current
      setIsFullscreen(active)
      if (active) lockLandscape()
      else if (!document.fullscreenElement) unlockOrientation()
    }
    document.addEventListener('fullscreenchange', onFs)
    return () => document.removeEventListener('fullscreenchange', onFs)
  }, [])

  useEffect(() => {
    if (!pulse) return
    const id = window.setTimeout(() => setPulse(null), 500)
    return () => window.clearTimeout(id)
  }, [pulse])

  const onStageKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement
    const inField =
      target !== e.currentTarget &&
      (target.tagName === 'INPUT' || target.tagName === 'SELECT' || target.tagName === 'TEXTAREA')
    revealControls()
    switch (e.key) {
      case ' ':
      case 'k':
        if (inField && target.tagName !== 'INPUT') return
        if (inField && (target as HTMLInputElement).type !== 'range') return
        e.preventDefault()
        togglePlay()
        break
      case 'ArrowLeft':
        if (inField) return
        e.preventDefault()
        seekTo(currentTime - 5)
        break
      case 'ArrowRight':
        if (inField) return
        e.preventDefault()
        seekTo(currentTime + 5)
        break
      case 'f':
        e.preventDefault()
        toggleFullscreen()
        break
      case 'm':
        e.preventDefault()
        toggleMute()
        break
      case 'c':
        e.preventDefault()
        toggleCaptions()
        break
      default:
        break
    }
  }

  // ---- scrub bar ----
  const timeFromPointer = (e: ReactPointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const ratio = rect.width > 0 ? (e.clientX - rect.left) / rect.width : 0
    return { ratio: Math.min(1, Math.max(0, ratio)), x: e.clientX - rect.left }
  }

  const progress = duration > 0 ? Math.min(1, Math.max(0, currentTime / duration)) : 0
  const cueTicks = duration
    ? recording.slideTimeline
        .map((seg) => seg.start)
        .filter((s) => s > 0 && s < duration)
        .map((s) => s / duration)
    : []

  const caption = captionForTime(
    recording.lines,
    currentTime,
    captionMode,
    selectedLocale,
    recording.sourceLocale
  )

  const contentRect: ContentRect = (() => {
    const sw = stageSize.width
    const sh = stageSize.height
    if (sw <= 0 || sh <= 0) return { left: 0, top: 0, width: 0, height: 0 }
    if (sw / sh > videoAspect) {
      const width = sh * videoAspect
      return { left: (sw - width) / 2, top: 0, width, height: sh }
    }
    const height = sw / videoAspect
    return { left: 0, top: (sh - height) / 2, width: sw, height }
  })()
  const slideStyle = rectStyle(slideRegion, contentRect)
  const contentRectRef = useRef(contentRect)
  contentRectRef.current = contentRect
  const speakerStyle = speakerBox ? rectStyle(speakerBox, contentRect) : undefined
  const captionBottom = showControls ? '64px' : '16px'

  const ctrlBtn =
    'inline-flex size-9 items-center justify-center rounded-full text-white hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white/80 transition-colors'

  return (
    <div
      ref={stageRef}
      data-testid="unified-recording-stage"
      data-controls-visible={showControls ? 'true' : 'false'}
      tabIndex={0}
      role="region"
      aria-label={t('recording_stage_label')}
      onKeyDown={onStageKeyDown}
      onPointerMove={revealControls}
      onPointerLeave={() => {
        if (!keepControls) scheduleHide()
      }}
      className="group relative aspect-video w-full select-none overflow-hidden rounded-xl bg-black shadow-lg outline-none focus-visible:ring-2 focus-visible:ring-primary/70 [&:fullscreen]:aspect-auto [&:fullscreen]:h-screen [&:fullscreen]:w-screen [&:fullscreen]:rounded-none"
      style={{ cursor: showControls ? 'default' : 'none' }}
    >
      {/* Layer 1: 元動画（常にマウント、ネイティブ controls なし） */}
      {!mediaError ? (
        <video
          ref={videoRef}
          key={videoUrl}
          src={videoUrl}
          playsInline
          crossOrigin="anonymous"
          preload="auto"
          data-testid="stage-video"
          onLoadedMetadata={handleLoadedMetadata}
          onTimeUpdate={(e) => onTimeChange(e.currentTarget.currentTime)}
          onSeeked={(e) => onTimeChange(e.currentTarget.currentTime)}
          onPlay={() => setIsPlaying(true)}
          onPause={() => setIsPlaying(false)}
          onEnded={() => setIsPlaying(false)}
          onVolumeChange={(e) => {
            setMuted(e.currentTarget.muted)
            setVolume(e.currentTarget.volume)
          }}
          onError={() => setFailedVideoUrl(videoUrl)}
          className="absolute inset-0 size-full object-contain"
        />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-neutral-900 p-5 text-center text-white/80">
          <p className="text-sm font-medium">{t('recording_media_unavailable_title')}</p>
          <p className="max-w-md text-xs text-white/60">
            {t('recording_media_unavailable_description')}
          </p>
        </div>
      )}

      {/* クリックで再生/一時停止（コントロールより下の透明レイヤー） */}
      <div
        data-testid="stage-click-layer"
        className="absolute inset-0 z-10"
        onClick={() => {
          togglePlay()
          stageRef.current?.focus({ preventScroll: true })
        }}
        onDoubleClick={(e) => {
          e.preventDefault()
          toggleFullscreen()
        }}
      />

      {/* Layer 2: 翻訳スライド（ダブルバッファ済みキャンバス） */}
      <canvas
        ref={slideCanvasRef}
        data-testid="stage-slide-canvas"
        data-visible={slideVisible ? 'true' : 'false'}
        data-page={activeSlidePage ?? ''}
        aria-hidden="true"
        style={slideStyle}
        className={`pointer-events-none absolute z-20 ${slideVisible ? 'opacity-100' : 'opacity-0'}`}
      />
      {/* スライド PDF はあるがまだ最初の描画前: 日本語スライドの漏れを防ぐ黒カバー */}
      {slideWanted && !paintedSlide && (
        <div
          data-testid="stage-slide-pending-cover"
          style={slideStyle}
          className="pointer-events-none absolute z-20 bg-black"
        />
      )}

      {/* Layer 3: スライドに重なる話者枠だけ、元動画の同じ位置へ描き戻す */}
      {speakerBox && !mediaError && !pipFailed && speakerOverlapsSlide && (
        <canvas
          ref={pipCanvasRef}
          data-testid="stage-speaker-pip"
          data-visible={pipActive ? 'true' : 'false'}
          aria-hidden="true"
          style={speakerStyle}
          className={`pointer-events-none absolute z-30 rounded-none border-0 shadow-none ${
            pipActive ? 'opacity-100' : 'opacity-0'
          }`}
        />
      )}

      {/* 中央の再生/一時停止パルス */}
      {pulse && (
        <div
          key={pulse.id}
          className="pointer-events-none absolute inset-0 z-40 flex items-center justify-center"
        >
          <span className="flex size-16 items-center justify-center rounded-full bg-black/55 text-white animate-[ping_0.5s_ease-out_1]">
            {pulse.playing ? <Play className="size-7" /> : <Pause className="size-7" />}
          </span>
        </div>
      )}

      {/* Layer 4: 字幕 */}
      {caption && (
        <div
          className="pointer-events-none absolute inset-x-0 z-40 flex justify-center px-6 transition-[bottom] duration-200"
          style={{ bottom: captionBottom }}
        >
          <span
            data-testid="recording-caption-overlay"
            lang={caption.locale}
            dir={caption.direction}
            className="max-w-[80%] rounded bg-black/75 px-2.5 py-0.5 text-center text-[clamp(12px,1.35vw,20px)] font-medium leading-snug text-white"
          >
            {caption.text}
          </span>
        </div>
      )}

      {/* Layer 5: コントロールバー */}
      <div
        ref={controlsRef}
        data-testid="stage-controls"
        dir="ltr"
        onPointerEnter={() => setControlsHovered(true)}
        onPointerLeave={() => setControlsHovered(false)}
        onFocus={() => setControlsFocused(true)}
        onBlur={(e) => {
          if (!controlsRef.current?.contains(e.relatedTarget as Node | null)) {
            setControlsFocused(false)
          }
        }}
        onClick={(e) => e.stopPropagation()}
        className={`absolute inset-x-0 bottom-0 z-50 bg-gradient-to-t from-black/85 via-black/55 to-transparent px-2 pb-2 pt-10 text-white transition-opacity sm:px-3 duration-200 ${
          showControls ? 'opacity-100' : 'pointer-events-none opacity-0'
        }`}
      >
        {/* シークバー */}
        <div
          data-testid="stage-scrubber"
          role="slider"
          tabIndex={0}
          aria-label={t('recording_seek')}
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(currentTime)}
          aria-valuetext={`${formatTime(currentTime)} / ${formatTime(duration)}`}
          className="group/scrub relative flex h-4 cursor-pointer items-center"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture?.(e.pointerId)
            setScrubbing(true)
            seekTo(timeFromPointer(e).ratio * duration)
          }}
          onPointerMove={(e) => {
            const { ratio, x } = timeFromPointer(e)
            setHoverPreview({ x, time: ratio * duration })
            if (scrubbing) seekTo(ratio * duration)
          }}
          onPointerUp={(e) => {
            e.currentTarget.releasePointerCapture?.(e.pointerId)
            setScrubbing(false)
          }}
          onPointerLeave={() => setHoverPreview(null)}
        >
          <div className="relative h-1 w-full rounded-full bg-white/30 transition-[height] group-hover/scrub:h-1.5">
            {hoverPreview && duration > 0 && (
              <div
                className="absolute inset-y-0 left-0 rounded-full bg-white/30"
                style={{ width: `${(hoverPreview.time / duration) * 100}%` }}
              />
            )}
            <div
              className="absolute inset-y-0 left-0 rounded-full bg-red-600"
              style={{ width: `${progress * 100}%` }}
            />
            {cueTicks.map((ratio, i) => (
              <span
                key={`${ratio}-${i}`}
                data-testid="stage-cue-tick"
                className="absolute top-0 h-full w-0.5 -translate-x-1/2 bg-white/80"
                style={{ left: `${ratio * 100}%` }}
              />
            ))}
            <span
              className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-red-600 shadow"
              style={{ left: `${progress * 100}%` }}
            />
          </div>
          {hoverPreview && (
            <span
              data-testid="stage-hover-time"
              className="pointer-events-none absolute -top-7 -translate-x-1/2 rounded bg-black/85 px-1.5 py-0.5 text-[11px] font-mono tabular-nums text-white"
              style={{ left: hoverPreview.x }}
            >
              {formatTime(hoverPreview.time)}
            </span>
          )}
        </div>

        <div className="mt-1 flex min-w-0 items-center justify-between gap-1 sm:gap-2">
          <div className="flex min-w-0 items-center gap-0.5 sm:gap-1">
            <button
              type="button"
              onClick={togglePlay}
              aria-label={playing ? t('recording_pause') : t('recording_play')}
              className={ctrlBtn}
            >
              {playing ? (
                <Pause className="size-5 fill-current" />
              ) : (
                <Play className="size-5 fill-current" />
              )}
            </button>
            {!mediaError && (
              <div className="group/vol flex items-center">
                <button
                  type="button"
                  onClick={toggleMute}
                  aria-label={muted || volume === 0 ? t('recording_unmute') : t('recording_mute')}
                  className={ctrlBtn}
                >
                  {muted || volume === 0 ? (
                    <VolumeX className="size-5" />
                  ) : (
                    <Volume2 className="size-5" />
                  )}
                </button>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={muted ? 0 : volume}
                  aria-label={t('recording_volume')}
                  onChange={(e) => changeVolume(Number(e.target.value))}
                  className="h-1 w-0 accent-white opacity-0 transition-all group-hover/vol:w-16 group-hover/vol:opacity-100 focus:w-16 focus:opacity-100"
                />
              </div>
            )}
            <span
              className="ms-1 font-mono text-xs tabular-nums text-white/90"
              data-testid="stage-time"
            >
              {formatTime(currentTime)} / {formatTime(duration)}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-0.5 sm:gap-1">
            <label className="relative inline-flex items-center">
              <span className="sr-only">{t('recording_language_label')}</span>
              <select
                aria-label={t('recording_language_label')}
                value={selectedLocale}
                onChange={(e) => handleSelectLocale(e.target.value)}
                className="h-8 max-w-24 cursor-pointer appearance-none truncate rounded-full bg-white/15 px-2 text-xs font-medium text-white hover:bg-white/25 focus:outline-none sm:max-w-none sm:px-3 [&>option]:text-black"
              >
                {recording.availableLocales.map((code) => (
                  <option key={code} value={code}>
                    {getLocaleNativeLabel(code)}
                  </option>
                ))}
              </select>
            </label>

            <label className="relative hidden items-center sm:inline-flex">
              <Gauge className="pointer-events-none absolute start-2 size-3.5 text-white/80" />
              <span className="sr-only">{t('recording_speed_label')}</span>
              <select
                aria-label={t('recording_speed_label')}
                value={playbackRate}
                onChange={(e) => onPlaybackRateChange(Number(e.target.value))}
                className="h-8 cursor-pointer appearance-none rounded-full bg-white/15 ps-7 pe-2 text-xs font-medium text-white hover:bg-white/25 focus:outline-none [&>option]:text-black"
              >
                {PLAYBACK_RATES.map((rate) => (
                  <option key={rate} value={rate}>
                    {rate}x
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              onClick={toggleCaptions}
              aria-label={t('recording_captions_label')}
              aria-pressed={captionMode !== 'off'}
              className={`${ctrlBtn} relative ${captionMode !== 'off' ? '' : 'text-white/60'}`}
            >
              <span className="text-[11px] font-bold tracking-wide">CC</span>
              {captionMode !== 'off' && (
                <span className="absolute bottom-1 left-1/2 h-0.5 w-4 -translate-x-1/2 rounded bg-red-500" />
              )}
            </button>

            {canCompareSlides && (
              <button
                type="button"
                onClick={onToggleCompare}
                aria-pressed={compareOpen}
                className={`hidden h-8 items-center gap-1 rounded-full px-2.5 text-xs font-medium transition-colors sm:inline-flex ${
                  compareOpen ? 'bg-white text-black' : 'bg-white/15 text-white hover:bg-white/25'
                }`}
              >
                <Columns2 className="size-3.5" />
                <span className="hidden sm:inline">{t('recording_compare_slides')}</span>
              </button>
            )}

            <button
              type="button"
              onClick={toggleFullscreen}
              aria-label={isFullscreen ? t('recording_exit_fullscreen') : t('recording_fullscreen')}
              data-testid="stage-fullscreen"
              className={`${ctrlBtn} shrink-0`}
            >
              {isFullscreen ? <Minimize className="size-5" /> : <Maximize className="size-5" />}
            </button>
          </div>
        </div>
      </div>

      {/* 動画なし時の疑似再生ボタン（ステージ左下ではなく中央下に控えめに） */}
      {mediaError && (
        <div className="absolute bottom-16 start-3 z-[60]">
          <Button type="button" size="sm" variant="outline" onClick={togglePlay}>
            {simPlaying ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
          </Button>
        </div>
      )}
    </div>
  )
}
