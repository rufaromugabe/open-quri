import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ChatMarkdown } from './chat-markdown'
import { RECORDING_SEEK_EVENT, type RecordingSeekDetail } from '@/lib/recording-moment-chip'

const answer =
  'EDA is exploratory analysis. [2:09](/courses/sample/lectures/lecture-01/recording?t=129.00#quri-moment) Next sentence.'

describe('time chips inside an answer', () => {
  it('renders a placed moment as a small chip after the sentence', () => {
    const { container } = render(<ChatMarkdown>{answer}</ChatMarkdown>)
    const chip = container.querySelector('[data-slot="recording-moment-chip"]')
    expect(chip).not.toBeNull()
    expect(chip?.textContent).toBe('2:09')
    expect(chip?.getAttribute('href')).toBe(
      '/courses/sample/lectures/lecture-01/recording?t=129.00'
    )
    expect(container.querySelector('p')?.textContent).toContain('analysis. 2:09 Next')
  })

  it('leaves ordinary recording links as normal links', () => {
    const { container } = render(
      <ChatMarkdown>
        {'[2:09](/courses/sample/lectures/lecture-01/recording?t=129.00)'}
      </ChatMarkdown>
    )
    expect(container.querySelector('[data-slot="recording-moment-chip"]')).toBeNull()
  })

  it('opens the recording moment when no player is on the page', async () => {
    window.history.replaceState(null, '', '/chat/thread')
    const { container } = render(<ChatMarkdown>{answer}</ChatMarkdown>)
    await userEvent.click(container.querySelector('[data-slot="recording-moment-chip"]')!)
    expect(window.location.pathname + window.location.search).toBe(
      '/courses/sample/lectures/lecture-01/recording?t=129.00'
    )
  })

  it('asks the same-page player to seek instead of navigating', async () => {
    window.history.replaceState(null, '', '/courses/sample/lectures/lecture-01/recording')
    const listener = vi.fn((event: Event) => {
      ;(event as CustomEvent<RecordingSeekDetail>).detail.handled = true
    })
    window.addEventListener(RECORDING_SEEK_EVENT, listener)
    const { container } = render(<ChatMarkdown>{answer}</ChatMarkdown>)
    await userEvent.click(container.querySelector('[data-slot="recording-moment-chip"]')!)
    window.removeEventListener(RECORDING_SEEK_EVENT, listener)
    expect(listener).toHaveBeenCalledTimes(1)
    const detail = (listener.mock.calls[0][0] as CustomEvent<RecordingSeekDetail>).detail
    expect(detail.seconds).toBe(129)
    expect(detail.endSeconds).toBeNull()
    expect(window.location.pathname).toBe('/courses/sample/lectures/lecture-01/recording')
    expect(screen.getByRole('link')).toBeInTheDocument()
  })

  it('dispatches both start and end when a range chip is clicked on the same page', async () => {
    const rangeAnswer =
      'Topic explained. [12:40\u201313:25](/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00#quri-moment)'
    window.history.replaceState(null, '', '/courses/sample/lectures/lecture-01/recording')
    const listener = vi.fn((event: Event) => {
      ;(event as CustomEvent<RecordingSeekDetail>).detail.handled = true
    })
    window.addEventListener(RECORDING_SEEK_EVENT, listener)
    const { container } = render(<ChatMarkdown>{rangeAnswer}</ChatMarkdown>)
    const chip = container.querySelector('[data-slot="recording-moment-chip"]')
    expect(chip?.textContent).toBe('12:40\u201313:25')
    expect(chip?.getAttribute('href')).toBe(
      '/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00'
    )
    await userEvent.click(chip!)
    window.removeEventListener(RECORDING_SEEK_EVENT, listener)
    expect(listener).toHaveBeenCalledTimes(1)
    const detail = (listener.mock.calls[0][0] as CustomEvent<RecordingSeekDetail>).detail
    expect(detail.seconds).toBe(760)
    expect(detail.endSeconds).toBe(805)
  })
})
