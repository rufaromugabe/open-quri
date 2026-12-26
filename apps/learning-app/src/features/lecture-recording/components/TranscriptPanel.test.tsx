import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { TranscriptPanel } from './TranscriptPanel'
import { useLocaleStore } from '@/stores/localeStore'
import { buildDemoRecording } from '@/mocks/handlers/recordings'

describe('TranscriptPanel', () => {
  beforeEach(() => {
    useLocaleStore.setState({ locale: 'en' })
  })

  it('renders Arabic lines with dir="rtl" and allows seeking and slide jump', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')
    const onSeekToLine = vi.fn()
    const onSelectSlidePage = vi.fn()

    render(
      <TranscriptPanel
        lines={demo.lines}
        selectedLocale="ar"
        sourceLocale="ja"
        currentTime={26}
        showSourceInline={false}
        searchQuery=""
        onToggleShowSourceInline={vi.fn()}
        onSearchQueryChange={vi.fn()}
        onSeekToLine={onSeekToLine}
        onSelectSlidePage={onSelectSlidePage}
      />
    )

    const arButton = screen.getByText(demo.lines[0]!.text.ar!)
    expect(arButton).toHaveAttribute('dir', 'rtl')
    expect(arButton).toHaveAttribute('lang', 'ar')

    fireEvent.click(arButton)
    expect(onSeekToLine).toHaveBeenCalledWith(demo.lines[0])

    const slideChip = screen.getAllByText('Slide p.2')[0]!
    fireEvent.click(slideChip)
    expect(onSelectSlidePage).toHaveBeenCalledWith(2)
  })

  it('reveals original sourceLocale text inline when toggled', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')

    render(
      <TranscriptPanel
        lines={demo.lines}
        selectedLocale="es"
        sourceLocale="ja"
        currentTime={0}
        showSourceInline={true}
        searchQuery=""
        onToggleShowSourceInline={vi.fn()}
        onSearchQueryChange={vi.fn()}
        onSeekToLine={vi.fn()}
        onSelectSlidePage={vi.fn()}
      />
    )

    expect(screen.getByText(demo.lines[0]!.text.es!)).toBeInTheDocument()
    expect(screen.getByText(demo.lines[0]!.text.ja!)).toBeInTheDocument()
  })
})
