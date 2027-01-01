import type { MouseEvent } from 'react'
import { Play } from 'lucide-react'
import { useTranslation } from '@/i18n/messages'
import {
  RECORDING_SEEK_EVENT,
  type MomentChip,
  type RecordingSeekDetail,
} from '@/lib/recording-moment-chip'

/** Small time chip inside an answer; seeks the same-page player or opens the recording moment. */
export function RecordingMomentChip({ chip, label }: { chip: MomentChip; label: string }) {
  const t = useTranslation()

  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return
    }
    event.preventDefault()
    const here = window.location.pathname.replace(/\/+$/, '')
    if (here === chip.recordingPath) {
      const detail: RecordingSeekDetail = {
        path: chip.recordingPath,
        seconds: chip.seconds,
        endSeconds: chip.endSeconds,
        handled: false,
      }
      window.dispatchEvent(new CustomEvent(RECORDING_SEEK_EVENT, { detail }))
      if (detail.handled) return
    }
    // Client-side navigation: BrowserRouter follows popstate after pushState.
    window.history.pushState(null, '', chip.path)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }

  const ariaLabel = t(
    chip.endSeconds !== null ? 'recording_moment_range_chip_label' : 'recording_moment_chip_label',
    { time: label }
  )

  return (
    <a
      href={chip.path}
      onClick={onClick}
      data-slot="recording-moment-chip"
      data-seconds={chip.seconds}
      data-end-seconds={chip.endSeconds ?? undefined}
      aria-label={ariaLabel}
      title={ariaLabel}
      dir="ltr"
      className="relative mx-0.5 inline-flex h-[1.25rem] translate-y-[-0.05em] items-center gap-0.5 rounded-full border border-border bg-secondary/60 px-1.5 align-middle text-[0.6875rem] font-medium leading-none text-foreground/75 no-underline tabular-nums transition-colors before:absolute before:-inset-x-1 before:-inset-y-2 before:content-[''] hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
    >
      <Play className="size-2.5 shrink-0 fill-current" aria-hidden="true" />
      <span>{label}</span>
    </a>
  )
}
