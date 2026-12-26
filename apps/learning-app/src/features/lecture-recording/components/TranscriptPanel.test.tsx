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
  it('keeps the first line at the top on initial load even when offsetTop is page-relative', () => {
    const demo = buildDemoRecording('ai-basics', 'lecture-01')
    const rect = (top: number, height: number) =>
      ({
        top,
        bottom: top + height,
        height,
        left: 0,
        right: 0,
        width: 0,
        x: 0,
        y: top,
        toJSON: () => ({}),
      }) as DOMRect
    const rectSpy = vi
      .spyOn(HTMLElement.prototype, 'getBoundingClientRect')
      .mockImplementation(function (this: HTMLElement) {
        if (this.classList.contains('overflow-y-auto')) return rect(300, 400)
        // 行はリスト先頭から 8px の位置（リストはページ上の y=300 にある）
        const rows = Array.from(this.parentElement?.children ?? [])
        const index = Math.max(0, rows.indexOf(this))
        return rect(300 + 8 + index * 80, 72)
      })
    const offsetSpy = vi
      .spyOn(HTMLElement.prototype, 'offsetTop', 'get')
      .mockImplementation(function (this: HTMLElement) {
        // offsetParent がページ側の祖先のときのように、ページ基準の大きな値を返す
        const rows = Array.from(this.parentElement?.children ?? [])
        return 308 + Math.max(0, rows.indexOf(this)) * 80
      })

    try {
      const { container } = render(
        <TranscriptPanel
          lines={demo.lines}
          selectedLocale="en"
          sourceLocale="ja"
          currentTime={0}
          showSourceInline={false}
          searchQuery=""
          onToggleShowSourceInline={vi.fn()}
          onSearchQueryChange={vi.fn()}
          onSeekToLine={vi.fn()}
          onSelectSlidePage={vi.fn()}
        />
      )
      const list = container.querySelector<HTMLDivElement>('.overflow-y-auto')!
      expect(list.scrollTop).toBe(0)
      expect(list.querySelector('[data-active="true"]')).toBe(list.firstElementChild)
    } finally {
      rectSpy.mockRestore()
      offsetSpy.mockRestore()
    }
  })
})
