import { create } from 'zustand'
import type { CaptionMode, SlideViewMode } from '../types'

interface RecordingState {
  selectedLocale: string | null
  captionMode: CaptionMode
  playbackRate: number
  followSlides: boolean
  slideViewMode: SlideViewMode
  selectedSlideLocale: string | null
  showSourceInline: boolean
  searchQuery: string
  setSelectedLocale: (locale: string | null) => void
  setCaptionMode: (mode: CaptionMode) => void
  setPlaybackRate: (rate: number) => void
  setFollowSlides: (follow: boolean) => void
  setSlideViewMode: (mode: SlideViewMode) => void
  setSelectedSlideLocale: (locale: string | null) => void
  setShowSourceInline: (show: boolean) => void
  setSearchQuery: (query: string) => void
  reset: () => void
}

const INITIAL_STATE = {
  selectedLocale: null as string | null,
  captionMode: 'selected' as CaptionMode,
  playbackRate: 1,
  followSlides: true,
  slideViewMode: 'single' as SlideViewMode,
  selectedSlideLocale: null as string | null,
  showSourceInline: false,
  searchQuery: '',
}

export const useRecordingStore = create<RecordingState>()((set) => ({
  ...INITIAL_STATE,
  setSelectedLocale: (selectedLocale) => set({ selectedLocale }),
  setCaptionMode: (captionMode) => set({ captionMode }),
  setPlaybackRate: (playbackRate) => set({ playbackRate }),
  setFollowSlides: (followSlides) => set({ followSlides }),
  setSlideViewMode: (slideViewMode) => set({ slideViewMode }),
  setSelectedSlideLocale: (selectedSlideLocale) => set({ selectedSlideLocale }),
  setShowSourceInline: (showSourceInline) => set({ showSourceInline }),
  setSearchQuery: (searchQuery) => set({ searchQuery }),
  reset: () => set(INITIAL_STATE),
}))
