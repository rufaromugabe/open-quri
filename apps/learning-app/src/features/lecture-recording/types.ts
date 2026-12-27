import type { components } from '@quri/contracts/types'

export type LectureRecording = components['schemas']['LectureRecording']
export type RecordingMediaTrack = components['schemas']['RecordingMediaTrack']
export type RecordingSlides = components['schemas']['RecordingSlides']
export type RecordingTranscriptLine = components['schemas']['RecordingTranscriptLine']
export type RecordingSlideSegment = components['schemas']['RecordingSlideSegment']

export type CaptionMode = 'off' | 'selected' | 'source'
export type SlideViewMode = 'single' | 'side-by-side'
export type RecordingSpeakerBox = components['schemas']['RecordingSpeakerBox']
