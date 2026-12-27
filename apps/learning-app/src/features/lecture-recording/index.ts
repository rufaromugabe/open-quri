export { RecordingCard } from './components/RecordingCard'
export type { RecordingCardProps } from './components/RecordingCard'
export { RecordingPlayer } from './components/RecordingPlayer'
export type { RecordingPlayerHandle, RecordingPlayerProps } from './components/RecordingPlayer'
export { TranscriptPanel } from './components/TranscriptPanel'
export type { TranscriptPanelProps } from './components/TranscriptPanel'
export { SlidePane } from './components/SlidePane'
export type { SlidePaneProps } from './components/SlidePane'
export { useRecordingStore } from './stores/recordingStore'
export {
  resolveRecordingLocale,
  getLocaleNativeLabel,
  getLocaleTextDirection,
  resolveLineText,
  resolveMediaTrack,
  resolveSlideDocument,
  hasRecordingMediaForLocale,
} from './lib/locale'
export {
  activeLineIndex,
  activeSlidePage,
  captionForTime,
  revealScrollTop,
} from './lib/transcript-sync'
export { formatTime, clampSeekTime, PLAYBACK_RATES } from './lib/playback'
export type {
  LectureRecording,
  RecordingMediaTrack,
  RecordingSlides,
  RecordingTranscriptLine,
  RecordingSlideSegment,
  RecordingSpeakerBox,
  CaptionMode,
  SlideViewMode,
} from './types'
