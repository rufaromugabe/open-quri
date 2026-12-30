import { create } from 'zustand'
import type { CaptionMode } from '../types'

interface RecordingState {
  captionMode: CaptionMode
  playbackRate: number
  searchQuery: string
  setCaptionMode: (mode: CaptionMode) => void
  setPlaybackRate: (rate: number) => void
  setSearchQuery: (query: string) => void
  reset: () => void
}

const INITIAL_STATE = {
  captionMode: 'selected' as CaptionMode,
  playbackRate: 1,
  searchQuery: '',
}

export const useRecordingStore = create<RecordingState>()((set) => ({
  ...INITIAL_STATE,
  setCaptionMode: (captionMode) => set({ captionMode }),
  setPlaybackRate: (playbackRate) => set({ playbackRate }),
  setSearchQuery: (searchQuery) => set({ searchQuery }),
  reset: () => set(INITIAL_STATE),
}))
