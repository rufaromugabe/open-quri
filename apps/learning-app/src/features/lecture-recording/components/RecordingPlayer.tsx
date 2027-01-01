import {
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type Ref,
} from 'react'
import { Gauge, Maximize, Minimize, Pause, Play, Volume2, VolumeX } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { useTranslation } from '@/i18n/messages'
import type { CaptionMode, LectureRecording } from '../types'
import { resolveMediaTrack } from '../lib/locale'
import { activeSlideSegment, captionForTime } from '../lib/transcript-sync'
import { clampSeekTime, formatTime, PLAYBACK_RATES } from '../lib/playback'
import { mapSourceTimeToTrack, type MomentRange } from '../lib/recording-moment'
import { checkVideoStatus, videoRetryDecision } from '../lib/video-retry'
import {
  chooseHlsEngine,
  hlsPlaylistFor,
  hlsStartPosition,
  nativeHlsSrc,
  hlsErrorAction,
  lookupPlaylist,
} from '../lib/hls-playback'
import { useResolvedPdfUrl } from '../lib/use-resolved-pdf-url'
import {
  getCachedSlidePage,
  loadSharpSlidePage,
  renderSlidePage,
  slidePageImageWidth,
} from '../lib/pdf-page-cache'
import { SHARP_SLIDE_MIN_SCALE, currentConnection, shouldLoadSharpSlide } from '../lib/sharp-slide'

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
  /** 現在表示すべきスライドページ（1 始まり）。null はスライドなし区間で元動画をそのまま見せる */
  activeSlidePage: number | null
  /** Optional initial start position on the source timeline (?t=). */
  initialStart?: number | null
  /** Optional moment range on the source timeline (?t=&end=). */
  highlightRange?: MomentRange | null
  onClearHighlightRange?: () => void
  onTimeChange: (time: number) => void
  onCaptionModeChange: (mode: CaptionMode) => void
  onPlaybackRateChange: (rate: number) => void
}

interface VideoRetry {
  url: string
  time: number
  resume: boolean
  phase: 'waiting' | 'loading'
  metadata: boolean
  autoplayBlocked: boolean
  timer: number | null
  abort: AbortController | null
}

interface PlaybackSession {
  video: HTMLVideoElement
  url: string
  mode: 'unknown' | 'hlsjs' | 'native'
  load: (time: number) => void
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
  currentTime,
  captionMode,
  playbackRate,
  activeSlidePage,
  initialStart: initialStartProp = null,
  highlightRange = null,
  onClearHighlightRange,
  onTimeChange,
  onCaptionModeChange,
  onPlaybackRateChange,
}: RecordingPlayerProps) {
  const t = useTranslation()
  const stageRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const slideCanvasRef = useRef<HTMLCanvasElement>(null)
  const pipCanvasRef = useRef<HTMLCanvasElement>(null)
  const controlsRef = useRef<HTMLDivElement>(null)
  const pendingRestoreRef = useRef<{ time: number; resume: boolean } | null>(null)
  const lastPlaybackRef = useRef({ url: '', time: 0, playing: false })
  const hideTimerRef = useRef<number | null>(null)
  const paintedRef = useRef<{ url: string; page: number; width: number } | null>(null)

  const [failedVideoUrl, setFailedVideoUrl] = useState<string | null>(null)
  const [unsupportedVideoUrl, setUnsupportedVideoUrl] = useState<string | null>(null)
  const retryRef = useRef<VideoRetry | null>(null)
  const retryCountRef = useRef(0)
  const [retrying, setRetrying] = useState(false)
  const retryNowRef = useRef<() => void>(() => undefined)
  const playbackSessionRef = useRef<PlaybackSession | null>(null)
  const videoErrorRef = useRef<
    (
      video: HTMLVideoElement,
      options?: { hls?: boolean; code?: number | null; terminal?: boolean }
    ) => void
  >(() => undefined)
  const lastVideoFrameRef = useRef<HTMLCanvasElement | null>(null)
  const lastFrameSavedAtRef = useRef(0)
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
  const [paintedSlide, setPaintedSlide] = useState<{ url: string; page: number } | null>(null)
  const [pdfAttempt, setPdfAttempt] = useState(0)
  const holdCanvasRef = useRef<HTMLCanvasElement>(null)
  const [held, setHeld] = useState(true)
  const [presented, setPresented] = useState(false)
  const [showHoldSpinner, setShowHoldSpinner] = useState(false)
  const heldRef = useRef(true)
  const presentedRef = useRef(false)
  const resumeAfterHoldRef = useRef(false)
  const seekTargetRef = useRef<number | null>(null)
  const reappliedSeekRef = useRef<number | null>(null)
  const captureStageRef = useRef<() => void>(() => undefined)
  const [, setFailedPdfUrl] = useState<string | null>(null)
  const [pipFailed, setPipFailed] = useState(false)
  const [hoverPreview, setHoverPreview] = useState<{ x: number; time: number } | null>(null)
  const [scrubbing, setScrubbing] = useState(false)
  const [rangePaused, setRangePaused] = useState(false)
  const rangePausedRef = useRef(false)

  const resolvedMedia = resolveMediaTrack(recording.media, selectedLocale, recording.sourceLocale)
  const videoUrl = resolvedMedia?.track.videoUrl ?? ''
  const mediaError = !videoUrl || failedVideoUrl === videoUrl
  // Quri's display language can change the media. Keep position and play state across it.
  if (lastPlaybackRef.current.url !== videoUrl) {
    if (lastPlaybackRef.current.url) {
      pendingRestoreRef.current = {
        time: lastPlaybackRef.current.time || currentTime,
        resume: lastPlaybackRef.current.playing,
      }
    }
    lastPlaybackRef.current = { ...lastPlaybackRef.current, url: videoUrl }
  }
  const duration =
    mediaDuration && Number.isFinite(mediaDuration) && mediaDuration > 0
      ? mediaDuration
      : recording.duration

  const mappedRange: MomentRange | null =
    highlightRange && highlightRange.end > highlightRange.start
      ? {
          start: clampSeekTime(
            mapSourceTimeToTrack(highlightRange.start, recording.duration, mediaDuration),
            duration
          ),
          end: clampSeekTime(
            mapSourceTimeToTrack(highlightRange.end, recording.duration, mediaDuration),
            duration
          ),
        }
      : null

  useEffect(() => {
    rangePausedRef.current = false
    setRangePaused(false)
  }, [highlightRange?.start, highlightRange?.end])

  const activeSegment =
    activeSlidePage === null ? null : activeSlideSegment(recording.slideTimeline, currentTime)
  // Segment decks use only the selected slide language, with no fallback.
  const segmentDocuments = activeSegment?.documents ?? null
  const slideDocuments = segmentDocuments ?? recording.slides?.documents ?? {}
  // Slides follow the audio language only, and the source language uses the original video slides
  // directly with no translated overlay.
  const slideRef =
    selectedLocale === recording.sourceLocale ? null : (slideDocuments[selectedLocale] ?? null)
  const pdfUrl = useResolvedPdfUrl(slideRef)
  // A failed slide load is retried; it must not hide a painted slide or the hold.
  const pdfUsable = pdfUrl !== null

  // スライド描画の目標幅（デバイスピクセル、上限あり）
  const renderWidth = Math.min(
    MAX_RENDER_WIDTH,
    Math.max(1920, Math.round(stageSize.width * Math.min(window.devicePixelRatio || 1, 3)))
  )

  const slideOnScreen = activeSlidePage !== null && pdfUsable
  const slidePainted =
    slideOnScreen &&
    paintedSlide !== null &&
    paintedSlide.url === pdfUrl &&
    paintedSlide.page === activeSlidePage
  // Keep the last painted slide for this language on the canvas; the hold layer covers page changes.
  const slideVisible = slideOnScreen && paintedSlide !== null && paintedSlide.url === pdfUrl
  // A slide that has not loaded keeps the last complete picture covered.
  const slideSettled = !slideOnScreen || slidePainted

  // ---- imperative seek ----
  const beginHold = useCallback(() => {
    const video = videoRef.current
    if (!heldRef.current && presentedRef.current) captureStageRef.current()
    if (video && !video.paused) {
      resumeAfterHoldRef.current = true
      video.pause()
    }
    heldRef.current = true
    setHeld(true)
  }, [])

  const seekTo = useCallback(
    (time: number) => {
      const target = clampSeekTime(time, duration)
      if (mappedRange && target < mappedRange.end - 0.1) {
        rangePausedRef.current = false
        setRangePaused(false)
      }
      const video = videoRef.current
      beginHold()
      seekTargetRef.current = target
      reappliedSeekRef.current = null
      if (video && !mediaError) {
        if (retryRef.current) retryRef.current.time = target
        const alreadyAtTarget =
          video.readyState >= 1 && Math.abs(video.currentTime - target) < 0.25
        if (!alreadyAtTarget) {
          try {
            video.currentTime = target
          } catch {
            // jsdom やメタデータ未読込時は状態更新のみ行う
          }
        }
      }
      onTimeChange(target)
    },
    [duration, mappedRange, mediaError, onTimeChange, beginHold]
  )

  useImperativeHandle(ref, () => ({ seekTo }), [seekTo])

  useEffect(() => {
    const video = videoRef.current
    if (video) video.playbackRate = playbackRate
  }, [playbackRate, videoUrl])

  // 動画が無い場合の疑似タイムライン
  useEffect(() => {
    if (!mediaError || !simPlaying) return
    const id = window.setInterval(() => {
      const next = currentTime + 0.5 * playbackRate
      if (mappedRange && !rangePausedRef.current && next >= mappedRange.end) {
        rangePausedRef.current = true
        setRangePaused(true)
        setSimPlaying(false)
        onTimeChange(mappedRange.end)
        return
      }
      onTimeChange(next >= recording.duration ? 0 : next)
    }, 500)
    return () => window.clearInterval(id)
  }, [mediaError, simPlaying, currentTime, playbackRate, recording.duration, mappedRange, onTimeChange])

  const handleLoadedMetadata = () => {
    const video = videoRef.current
    if (!video) return
    video.playbackRate = playbackRate
    video.muted = muted
    video.volume = volume
    if (Number.isFinite(video.duration) && video.duration > 0) setMediaDuration(video.duration)
    if (video.videoWidth && video.videoHeight) setVideoAspect(video.videoWidth / video.videoHeight)
    const retry = retryRef.current
    if (retry) {
      if (retry.phase !== 'loading') return
      pendingRestoreRef.current = null
      retry.metadata = true
      const target = clampSeekTime(retry.time, recording.duration)
      retry.time = target
      seekTargetRef.current = target
      try {
        video.currentTime = target
      } catch {
        // The hold check will release the picture once the video is ready.
      }
      resumeAfterHoldRef.current = retry.resume
      if (retry.resume) {
        void Promise.resolve(video.play()).catch((reason: unknown) => {
          if (
            retryRef.current === retry &&
            reason instanceof DOMException &&
            reason.name === 'NotAllowedError'
          ) {
            retry.autoplayBlocked = true
            resumeAfterHoldRef.current = false
            lastPlaybackRef.current.playing = false
            setIsPlaying(false)
            completeVideoRetry(video)
          }
        })
      } else {
        video.pause()
      }
      return
    }
    const effectiveDuration =
      Number.isFinite(video.duration) && video.duration > 0 ? video.duration : recording.duration
    const pending = pendingRestoreRef.current
    if (pending) {
      pendingRestoreRef.current = null
      video.currentTime = clampSeekTime(pending.time, effectiveDuration)
      if (pending.resume) void video.play().catch(() => undefined)
      return
    }
    const pendingSeek = seekTargetRef.current
    if (pendingSeek !== null) {
      const target = clampSeekTime(pendingSeek, effectiveDuration)
      seekTargetRef.current = target
      if (Math.abs(video.currentTime - target) >= 0.25) {
        try {
          video.currentTime = target
        } catch {
          // The hold check will retry once seeking is possible.
        }
      }
    }
  }

  // Attach byte-range HLS.
  useEffect(() => {
    const video = videoRef.current
    if (!video || !videoUrl || mediaError) return
    const playlist = hlsPlaylistFor(videoUrl)
    const initialStart =
      pendingRestoreRef.current?.time ??
      seekTargetRef.current ??
      (initialStartProp !== null && initialStartProp > 0 ? initialStartProp : null) ??
      lastPlaybackRef.current.time ??
      0
    let cancelled = false
    let generation = 0
    let hls: import('hls.js').default | null = null
    let controller: AbortController | null = null

    const destroy = () => {
      generation += 1
      controller?.abort()
      controller = null
      const old = hls
      hls = null
      old?.destroy()
    }

    const setSource = (url: string) => {
      video.src = url
      if (retryRef.current) video.load()
    }

    const session: PlaybackSession = {
      video,
      url: videoUrl,
      mode: 'unknown',
      load: (time) => {
        destroy()
        const current = generation
        const stale = () => cancelled || current !== generation
        if (!playlist) {
          setFailedVideoUrl(videoUrl)
          return
        }
        if (session.mode === 'native') {
          setSource(nativeHlsSrc(playlist, retryRef.current?.time ?? seekTargetRef.current ?? time))
          return
        }
        void (async () => {
          controller = new AbortController()
          if (session.mode === 'unknown') {
            const found = await lookupPlaylist(playlist, controller.signal)
            if (stale()) return
            if (found === 'missing') {
              setFailedVideoUrl(videoUrl)
              return
            }
            if (found === 'retry') {
              videoErrorRef.current(video, { hls: true, code: 2 })
              return
            }
          }
          let Hls: typeof import('hls.js').default
          try {
            Hls = (await import('hls.js')).default
          } catch {
            if (stale()) return
            if (video.canPlayType('application/vnd.apple.mpegurl') !== '') {
              session.mode = 'native'
              setSource(nativeHlsSrc(playlist, time))
            } else {
              videoErrorRef.current(video, { hls: true, code: 2 })
            }
            return
          }
          if (stale()) return
          const latestTime = retryRef.current?.time ?? seekTargetRef.current ?? time
          const engine = chooseHlsEngine({
            mseSupported: Hls.isSupported(),
            nativeHls: video.canPlayType('application/vnd.apple.mpegurl') !== '',
          })
          if (engine === 'hlsjs') {
            const instance = new Hls({
              startPosition: hlsStartPosition(latestTime),
              xhrSetup: (xhr) => {
                xhr.withCredentials = true
              },
            })
            hls = instance
            session.mode = 'hlsjs'
            instance.on(Hls.Events.ERROR, (_event, data) => {
              if (!data.fatal || stale()) return
              const action = hlsErrorAction(
                data.type,
                String(data.details),
                data.response?.code,
                retryCountRef.current
              )
              destroy()
              videoErrorRef.current(video, {
                hls: true,
                code: data.type === 'networkError' ? 2 : 3,
                terminal: action === 'unavailable',
              })
            })
            instance.loadSource(playlist)
            instance.attachMedia(video)
            return
          }
          if (engine === 'native') {
            session.mode = 'native'
            setSource(nativeHlsSrc(playlist, latestTime))
            return
          }
          setUnsupportedVideoUrl(videoUrl)
          setFailedVideoUrl(videoUrl)
        })()
      },
    }
    playbackSessionRef.current = session
    session.load(initialStart)
    return () => {
      cancelled = true
      destroy()
      if (playbackSessionRef.current === session) playbackSessionRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- attach once per media element and source
  }, [videoUrl, mediaError])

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

  const clearVideoRetry = useCallback(() => {
    const retry = retryRef.current
    if (retry) {
      if (retry.timer !== null) window.clearTimeout(retry.timer)
      retry.abort?.abort()
    }
    retryRef.current = null
  }, [])

  const saveVideoFrame = useCallback((video: HTMLVideoElement, force = false) => {
    if (
      retryRef.current ||
      video.error ||
      heldRef.current ||
      video.readyState < 2 ||
      !video.videoWidth ||
      !video.videoHeight
    )
      return
    const now = Date.now()
    if (!force && now - lastFrameSavedAtRef.current < 500) return
    lastFrameSavedAtRef.current = now
    try {
      const canvas = lastVideoFrameRef.current ?? document.createElement('canvas')
      const width = Math.min(video.videoWidth, 1280)
      const height = Math.max(1, Math.round((width * video.videoHeight) / video.videoWidth))
      if (canvas.width !== width) canvas.width = width
      if (canvas.height !== height) canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.drawImage(video, 0, 0, width, height)
      lastVideoFrameRef.current = canvas
    } catch {
      // Keep the previous saved frame.
    }
  }, [])

  const completeVideoRetry = useCallback(
    (video: HTMLVideoElement) => {
      const retry = retryRef.current
      if (
        !retry ||
        retry.phase !== 'loading' ||
        !retry.metadata ||
        video.error ||
        video.seeking ||
        video.readyState < 2
      )
        return
      if (retry.resume && video.paused && !retry.autoplayBlocked) return
      clearVideoRetry()
      retryCountRef.current = 0
      setRetrying(false)
    },
    [clearVideoRetry]
  )

  retryNowRef.current = () => {
    const retry = retryRef.current
    const video = videoRef.current
    if (!retry || retry.phase !== 'waiting' || !video || retry.url !== videoUrl) return
    if (retry.timer !== null) window.clearTimeout(retry.timer)
    retry.timer = null
    retry.phase = 'loading'
    retry.metadata = false
    retryCountRef.current += 1
    pendingRestoreRef.current = { time: retry.time, resume: retry.resume }
    const session = playbackSessionRef.current
    if (session && session.video === video && session.url === videoUrl) session.load(retry.time)
    else {
      const retryPlaylist = hlsPlaylistFor(retry.url)
      if (retryPlaylist) {
        video.setAttribute('src', retryPlaylist)
        video.load()
      } else {
        setFailedVideoUrl(videoUrl)
      }
    }
  }

  const handleVideoError = (
    video: HTMLVideoElement,
    options?: { hls?: boolean; code?: number | null; terminal?: boolean }
  ) => {
    const error = video.error
    const session = playbackSessionRef.current
    const active = session && session.video === video ? session : null
    let terminal = options?.terminal ?? false
    if (!options?.hls && active?.mode === 'native') {
      // A decode failure, or an unsupported source, means native HLS cannot play it.
      terminal = error?.code === 3 || (error?.code === 4 && retryCountRef.current > 0)
    }
    const previous = retryRef.current
    if (previous && previous.url === videoUrl && previous.phase === 'waiting') return
    const errorCode = options?.hls ? options.code : error?.code
    const same = previous?.url === videoUrl ? previous : null
    const pending = pendingRestoreRef.current
    let time: number
    if (seekTargetRef.current !== null) time = seekTargetRef.current
    else if (same && !same.metadata) time = same.time
    else if (pending) time = pending.time
    else if (video.currentTime > 0) time = video.currentTime
    else
      time =
        lastVideoFrameRef.current || presentedRef.current
          ? lastPlaybackRef.current.time
          : currentTime

    const resume = same
      ? same.resume
      : pending
        ? pending.resume
        : !video.ended &&
          (resumeAfterHoldRef.current || lastPlaybackRef.current.playing || !video.paused)

    clearVideoRetry()
    const retry: VideoRetry = {
      url: videoUrl,
      time,
      resume,
      phase: 'waiting',
      metadata: false,
      autoplayBlocked: false,
      timer: null,
      abort: typeof AbortController !== 'undefined' ? new AbortController() : null,
    }
    retryRef.current = retry
    lastPlaybackRef.current.time = time
    lastPlaybackRef.current.playing = resume
    seekTargetRef.current = time
    pendingRestoreRef.current = { time, resume }
    if (!heldRef.current && presentedRef.current) captureStageRef.current()
    heldRef.current = true
    setHeld(true)
    resumeAfterHoldRef.current = resume
    setIsPlaying(resume)
    setRetrying(true)
    setShowHoldSpinner(true)
    if (!video.paused) video.pause()

    const showUnavailable = () => {
      if (retryRef.current !== retry) return
      pendingRestoreRef.current = { time: retry.time, resume: retry.resume }
      clearVideoRetry()
      retryCountRef.current = 0
      resumeAfterHoldRef.current = false
      setRetrying(false)
      setFailedVideoUrl(videoUrl)
    }

    const initial = terminal
      ? ({ action: 'unavailable' } as const)
      : videoRetryDecision(videoUrl, errorCode, null, retryCountRef.current)
    if (initial.action === 'unavailable') {
      showUnavailable()
      return
    }
    retry.timer = window.setTimeout(() => retryNowRef.current(), initial.delayMs)
    const playlist = hlsPlaylistFor(videoUrl)
    if (!playlist) {
      showUnavailable()
      return
    }
    void checkVideoStatus(playlist, retry.abort?.signal).then((status) => {
      if (retryRef.current !== retry) return
      if (
        status === 410 ||
        videoRetryDecision(videoUrl, errorCode, status, 0).action === 'unavailable'
      ) {
        showUnavailable()
      }
    })
  }
  videoErrorRef.current = handleVideoError

  useEffect(() => {
    retryCountRef.current = 0
    setRetrying(false)
    const onOnline = () => retryNowRef.current()
    window.addEventListener('online', onOnline)
    return () => {
      window.removeEventListener('online', onOnline)
      clearVideoRetry()
    }
  }, [videoUrl, clearVideoRetry])

  const retryUnavailable = () => {
    if (!videoUrl) {
      window.location.reload()
      return
    }
    clearVideoRetry()
    retryCountRef.current = 0
    pendingRestoreRef.current = {
      time: currentTime,
      resume: pendingRestoreRef.current?.resume ?? false,
    }
    setSimPlaying(false)
    heldRef.current = true
    setHeld(true)
    setUnsupportedVideoUrl(null)
    setFailedVideoUrl(null)
  }

  // ---- Layer 2: スライド描画とプリフェッチ ----
  const slideRegion: NormalizedRect =
    activeSegment?.slideRegion ?? recording.slideRegion ?? FULL_FRAME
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
      setPaintedSlide({ url: pdfUrl, page: activeSlidePage })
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
            if (cancelled) return
            setFailedPdfUrl(pdfUrl)
            window.setTimeout(() => {
              setFailedPdfUrl((failed) => (failed === pdfUrl ? null : failed))
              setPdfAttempt((n) => n + 1)
            }, 2000)
          })
      }

      const prefetchNext = () => {
        if (cancelled || activeSlidePage === null) return
        const upcoming: number[] = []
        for (const seg of recording.slideTimeline) {
          if (
            seg.start > currentTime &&
            !upcoming.includes(seg.page) &&
            seg.page !== activeSlidePage
          ) {
            upcoming.push(seg.page)
          }
          if (upcoming.length >= 2) break
        }
        for (const p of upcoming) {
          if (p < 1) continue
          if (getCachedSlidePage(pdfUrl, p, renderWidth)) continue
          renderSlidePage(pdfUrl, p, renderWidth).catch(() => undefined)
        }
      }
      if (getCachedSlidePage(pdfUrl, activeSlidePage, renderWidth)) prefetchNext()
      else {
        void renderSlidePage(pdfUrl, activeSlidePage, renderWidth)
          .then(() => prefetchNext())
          .catch(() => undefined)
      }
    }
    return () => {
      cancelled = true
    }
    // currentTime は先読み対象の更新にのみ使う
    // eslint-disable-next-line react-hooks/exhaustive-deps -- currentTime は先読み対象の更新にのみ使う
  }, [
    pdfUrl,
    pdfUsable,
    activeSlidePage,
    renderWidth,
    stageSize.width,
    stageSize.height,
    sizeKey,
    pdfAttempt,
  ])

  // Draw a sharper copy over the small picture only when the screen and the connection allow it.
  useEffect(() => {
    if (!pdfUrl || !slidePainted || activeSlidePage === null || stageSize.width === 0) return
    const display = slideCanvasRef.current
    const video = videoRef.current
    if (!display || !video) return
    const small = getCachedSlidePage(pdfUrl, activeSlidePage, renderWidth)
    const sourceWidth = small ? slidePageImageWidth(small) : null
    if (sourceWidth === null) return
    const shownWidth = display.clientWidth || stageSize.width * slideRegion.width
    if (shownWidth * canvasDpr() < sourceWidth * SHARP_SLIDE_MIN_SCALE) return
    let cancelled = false
    let started = false
    const page = activeSlidePage
    const connection = currentConnection()
    const events = ['progress', 'canplay', 'canplaythrough', 'loadeddata', 'seeked', 'timeupdate']

    const stopListening = () => {
      for (const event of events) video.removeEventListener(event, check)
      connection?.removeEventListener?.('change', check)
    }

    function check() {
      if (cancelled || started || !video || !pdfUrl) return
      const allowed = shouldLoadSharpSlide({
        deviceWidth: shownWidth * canvasDpr(),
        sourceWidth: sourceWidth ?? 0,
        currentTime: video.currentTime,
        duration: video.duration,
        buffered: video.buffered,
        connection,
      })
      if (!allowed) return
      started = true
      stopListening()
      void loadSharpSlidePage(pdfUrl, page)
        .then((sharp) => {
          if (cancelled || !sharp || !display || sharp.width <= (sourceWidth ?? 0)) return
          const painted = paintedRef.current
          if (!painted || painted.url !== pdfUrl || painted.page !== page) return
          paintSlide(
            display,
            sharp,
            contentRectRef.current.width * slideRegion.width,
            contentRectRef.current.height * slideRegion.height
          )
        })
        .catch(() => undefined)
    }

    for (const event of events) video.addEventListener(event, check)
    connection?.addEventListener?.('change', check)
    check()
    return () => {
      cancelled = true
      stopListening()
    }
  }, [
    pdfUrl,
    slidePainted,
    activeSlidePage,
    renderWidth,
    stageSize.width,
    stageSize.height,
    isFullscreen,
    slideRegion.width,
    slideRegion.height,
  ])

  // Hold the last complete picture until the new video frame and slide are both ready.
  useEffect(() => {
    if (!held) return
    const release = () => {
      seekTargetRef.current = null
      heldRef.current = false
      presentedRef.current = true
      setHeld(false)
      if (videoRef.current) saveVideoFrame(videoRef.current, true)
      setPresented(true)
      setShowHoldSpinner(false)
      const v = videoRef.current
      if (v && resumeAfterHoldRef.current) {
        resumeAfterHoldRef.current = false
        void v.play().catch(() => undefined)
      }
    }
    const check = () => {
      const v = videoRef.current
      if (!v || mediaError) {
        if (mediaError && slideSettled) release()
        return
      }
      const target = seekTargetRef.current
      const atTarget = target === null || Math.abs(v.currentTime - target) < 0.75
      const retry = retryRef.current
      if (retry && (!retry.metadata || v.error)) return
      if (
        !atTarget &&
        target !== null &&
        v.readyState >= 1 &&
        !v.seeking &&
        reappliedSeekRef.current !== target
      ) {
        reappliedSeekRef.current = target
        const effectiveDuration =
          Number.isFinite(v.duration) && v.duration > 0 ? v.duration : recording.duration
        try {
          v.currentTime = clampSeekTime(target, effectiveDuration)
        } catch {
          // Keep waiting until seeking succeeds.
        }
        return
      }
      if (v.readyState >= 2 && !v.seeking && atTarget && slideSettled) release()
      if (retry) completeVideoRetry(v)
    }
    check()
    const id = window.setInterval(check, 120)
    const spin = window.setTimeout(() => setShowHoldSpinner(true), 350)
    return () => {
      window.clearInterval(id)
      window.clearTimeout(spin)
    }
  }, [
    held,
    slideSettled,
    mediaError,
    videoUrl,
    activeSlidePage,
    currentTime,
    completeVideoRetry,
    saveVideoFrame,
  ])

  // A slide change whose page is not drawn yet holds the previous picture.
  useEffect(() => {
    if (!presentedRef.current || heldRef.current) return
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-event-handler -- holds the picture when the slide for the new time is not drawn yet
    if (slideOnScreen && !slidePainted) beginHold()
  }, [activeSlidePage, slideOnScreen, slidePainted, beginHold, pdfUrl])

  useLayoutEffect(() => {
    return () => {
      if (presentedRef.current && !heldRef.current) captureStageRef.current()
    }
  }, [videoUrl])
  useEffect(() => {
    if (!presentedRef.current) return
    heldRef.current = true
    setHeld(true)
  }, [videoUrl])

  // ---- Layer 3: 話者 PiP ----
  const speakerBox = recording.speakerBox ?? null
  // 話者枠がスライド矩形の外なら（スライド横に話者が並ぶ形式）元動画の話者がそのまま見えるので重ねない
  const speakerOverlapsSlide =
    Boolean(speakerBox) && !activeSegment?.slideRegion && rectsOverlap(speakerBox!, slideRegion)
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
  const keepControls = !playing || controlsHovered || controlsFocused || scrubbing || rangePaused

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
  const handlePlayOn = useCallback(() => {
    rangePausedRef.current = false
    setRangePaused(false)
    onClearHighlightRange?.()
    if (mediaError) {
      setSimPlaying(true)
      setPulse({ id: Date.now(), playing: true })
      return
    }
    const video = videoRef.current
    if (!video) return
    if (heldRef.current) {
      resumeAfterHoldRef.current = true
      setIsPlaying(true)
      setPulse({ id: Date.now(), playing: true })
      return
    }
    void Promise.resolve(video.play()).catch(() => undefined)
    setPulse({ id: Date.now(), playing: true })
  }, [mediaError, onClearHighlightRange])

  const togglePlay = useCallback(() => {
    if (rangePausedRef.current) {
      handlePlayOn()
      return
    }
    if (mediaError) {
      setSimPlaying((p) => !p)
      setPulse({ id: Date.now(), playing: !simPlaying })
      return
    }
    const video = videoRef.current
    if (!video) return
    const retry = retryRef.current
    if (retry) {
      retry.resume = !retry.resume
      resumeAfterHoldRef.current = retry.resume
      lastPlaybackRef.current.playing = retry.resume
      if (!retry.resume) video.pause()
      else if (retry.metadata) void Promise.resolve(video.play()).catch(() => undefined)
      setIsPlaying(retry.resume)
      setPulse({ id: Date.now(), playing: retry.resume })
      return
    }
    if (heldRef.current) {
      const wantPlay = !(resumeAfterHoldRef.current || isPlaying)
      resumeAfterHoldRef.current = wantPlay
      setIsPlaying(wantPlay)
      setPulse({ id: Date.now(), playing: wantPlay })
      return
    }
    if (!isPlaying || video.ended) {
      void Promise.resolve(video.play()).catch(() => undefined)
      setPulse({ id: Date.now(), playing: true })
    } else {
      video.pause()
      setPulse({ id: Date.now(), playing: false })
    }
  }, [mediaError, simPlaying, isPlaying, handlePlayOn])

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
  const rangeBar =
    mappedRange && duration > 0 && mappedRange.end > mappedRange.start
      ? {
          leftPercent: (mappedRange.start / duration) * 100,
          widthPercent: Math.max(0.5, ((mappedRange.end - mappedRange.start) / duration) * 100),
        }
      : null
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

  // Copy the visible picture (video, slide, speaker) so it can be held during a seek.
  captureStageRef.current = () => {
    const stage = stageRef.current
    const hold = holdCanvasRef.current
    if (!stage || !hold) return
    const rect = stage.getBoundingClientRect()
    if (rect.width < 2 || rect.height < 2) return
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    hold.width = Math.round(rect.width * dpr)
    hold.height = Math.round(rect.height * dpr)
    const ctx = hold.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.fillStyle = '#000'
    ctx.fillRect(0, 0, rect.width, rect.height)
    const place = (el: HTMLCanvasElement | HTMLVideoElement) => {
      const r = el.getBoundingClientRect()
      return [r.left - rect.left, r.top - rect.top, r.width, r.height] as const
    }
    const video = videoRef.current
    if (video && video.readyState >= 2 && !video.error) {
      try {
        const c = contentRectRef.current
        ctx.drawImage(video, c.left, c.top, c.width, c.height)
      } catch {
        // keep the dark background if the frame cannot be read
      }
    } else if (video && retryRef.current && lastVideoFrameRef.current) {
      try {
        const c = contentRectRef.current
        ctx.drawImage(lastVideoFrameRef.current, c.left, c.top, c.width, c.height)
      } catch {
        // Keep the remaining layers of the saved picture.
      }
    }
    const slide = slideCanvasRef.current
    if (slide && paintedRef.current && slide.dataset.visible === 'true') {
      ctx.drawImage(slide, ...place(slide))
    }
    const pip = pipCanvasRef.current
    if (pip && pip.dataset.visible === 'true') {
      ctx.drawImage(pip, ...place(pip))
    }
  }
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
          playsInline
          crossOrigin="anonymous"
          preload="auto"
          data-testid="stage-video"
          onLoadedMetadata={handleLoadedMetadata}
          onTimeUpdate={(e) => {
            const retry = retryRef.current
            if (retry && (!retry.metadata || e.currentTarget.error)) return
            saveVideoFrame(e.currentTarget)
            completeVideoRetry(e.currentTarget)
            const target = seekTargetRef.current
            if (e.currentTarget.seeking) return
            if (
              heldRef.current &&
              target !== null &&
              Math.abs(e.currentTarget.currentTime - target) > 0.75
            )
              return
            if (
              mappedRange &&
              !e.currentTarget.paused &&
              !rangePausedRef.current &&
              e.currentTarget.currentTime >= mappedRange.end
            ) {
              rangePausedRef.current = true
              setRangePaused(true)
              e.currentTarget.pause()
              lastPlaybackRef.current.playing = false
              lastPlaybackRef.current.time = mappedRange.end
              setIsPlaying(false)
              onTimeChange(mappedRange.end)
              return
            }
            lastPlaybackRef.current.time = e.currentTarget.currentTime
            onTimeChange(e.currentTarget.currentTime)
          }}
          onSeeked={(e) => {
            completeVideoRetry(e.currentTarget)
            if (retryRef.current && !retryRef.current.metadata) return
            if (heldRef.current && seekTargetRef.current !== null) return
            onTimeChange(e.currentTarget.currentTime)
          }}
          onLoadedData={(e) => completeVideoRetry(e.currentTarget)}
          onCanPlay={(e) => completeVideoRetry(e.currentTarget)}
          onPlaying={(e) => completeVideoRetry(e.currentTarget)}
          onPlay={(e) => {
            const retry = retryRef.current
            if (retry && !retry.resume) {
              e.currentTarget.pause()
              return
            }
            lastPlaybackRef.current.playing = true
            setIsPlaying(true)
          }}
          onPause={() => {
            if (retryRef.current) return
            lastPlaybackRef.current.playing = false
            setIsPlaying(false)
          }}
          onEnded={() => {
            lastPlaybackRef.current.playing = false
            setIsPlaying(false)
          }}
          onVolumeChange={(e) => {
            setMuted(e.currentTarget.muted)
            setVolume(e.currentTarget.volume)
          }}
          onError={(e) => handleVideoError(e.currentTarget)}
          className="absolute inset-0 size-full object-contain"
        />
      ) : (
        <div className="absolute inset-0 z-[45] flex flex-col items-center justify-center gap-2 bg-neutral-900 p-5 text-center text-white/80">
          <p className="text-sm font-medium">{t('recording_media_unavailable_title')}</p>
          <p className="max-w-md text-xs text-white/60">
            {t(
              unsupportedVideoUrl === videoUrl && videoUrl
                ? 'recording_media_hls_unsupported'
                : 'recording_media_unavailable_description'
            )}
          </p>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="border-white bg-white text-neutral-900 hover:bg-neutral-200 hover:text-neutral-900"
            onClick={retryUnavailable}
          >
            {t('recording_media_try_again')}
          </Button>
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
      <canvas
        ref={holdCanvasRef}
        data-testid="stage-hold"
        data-held={held ? 'true' : 'false'}
        aria-hidden="true"
        className={
          'pointer-events-none absolute inset-0 z-40 size-full bg-neutral-900 ' +
          (held ? 'opacity-100' : 'opacity-0')
        }
      />
      {((held && (showHoldSpinner || !presented)) || retrying) && !mediaError && (
        <div
          data-testid="stage-hold-spinner"
          className="pointer-events-none absolute inset-0 z-40 flex items-center justify-center"
        >
          <span className="size-9 animate-spin rounded-full border-[3px] border-white/30 border-t-white" />
        </div>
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

      {/* 範囲の終端で自動一時停止したときの「続けて再生」ボタン */}
      {rangePaused && mappedRange && (
        <div
          className="absolute bottom-14 end-3 z-[55]"
          onClick={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            data-testid="recording-play-on"
            onClick={handlePlayOn}
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border border-neutral-200 bg-white/95 px-3 text-xs font-medium text-neutral-900 shadow-sm backdrop-blur-sm transition-colors hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Play className="size-3.5 fill-current" aria-hidden="true" />
            <span>{t('recording_play_on')}</span>
          </button>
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
            {rangeBar && (
              <div
                data-testid="stage-range-highlight"
                className="pointer-events-none absolute inset-y-0 rounded-full bg-amber-200/70"
                style={{
                  left: `${rangeBar.leftPercent}%`,
                  width: `${rangeBar.widthPercent}%`,
                }}
              />
            )}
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
