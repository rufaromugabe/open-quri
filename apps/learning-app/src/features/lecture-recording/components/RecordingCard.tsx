import { PlayCircle } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { Badge } from '@quri/ui/badge'
import { useTranslation } from '@/i18n/messages'

export interface RecordingCardProps {
  duration: number
  onOpen: () => void
}

/** 講義画面に置く録画カード。表示するか（現在の表示言語の動画があるか）は LecturePage が判断する。 */
export function RecordingCard({ duration, onOpen }: RecordingCardProps) {
  const t = useTranslation()
  const minutes = Math.max(1, Math.round(duration / 60))

  return (
    <section
      aria-label={t('recording_card_title')}
      className="rounded-xl border border-border bg-card/80 p-4 backdrop-blur-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <PlayCircle className="size-4 text-primary shrink-0" />
            <h2 className="text-base font-semibold text-foreground">{t('recording_card_title')}</h2>
            <Badge variant="secondary">{t('recording_duration_minutes', { minutes })}</Badge>
          </div>
          <p className="text-sm text-secondary-foreground">{t('recording_card_description')}</p>
        </div>
        <Button size="sm" onClick={onOpen} className="shrink-0">
          <PlayCircle className="size-4" />
          {t('recording_card_open')}
        </Button>
      </div>
    </section>
  )
}
