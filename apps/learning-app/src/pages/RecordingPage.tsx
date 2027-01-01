import { useEffect } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Button } from '@quri/ui/button'
import { RecordingScreen } from '@/components/screen/recording/recording-screen'
import {
  parseMomentParam,
  resolveRecordingLocale,
  useRecordingStore,
} from '@/features/lecture-recording'

import { useApi } from '@/lib/api-context'
import { useTranslation } from '@/i18n/messages'
import { useLocaleStore } from '@/stores/localeStore'

export default function RecordingPage() {
  const t = useTranslation()
  const navigate = useNavigate()
  const $api = useApi()
  const displayLocale = useLocaleStore((s) => s.locale)
  const [searchParams] = useSearchParams()
  // ?t=<seconds> (and optional &end=<seconds>) opens the recording at that moment or range.
  const momentParam = searchParams.get('t')
  const endParam = searchParams.get('end')
  const startAt = parseMomentParam(momentParam)
  const rawEndAt = parseMomentParam(endParam)
  const endAt = startAt !== null && rawEndAt !== null && rawEndAt > startAt ? rawEndAt : null
  const startAtKey = endParam ? `${momentParam ?? ''}|${endParam}` : momentParam
  const { courseSlug, lectureSlug } = useParams<{
    courseSlug: string
    lectureSlug: string
  }>()

  const {
    captionMode,
    playbackRate,
    searchQuery,
    setCaptionMode,
    setPlaybackRate,
    setSearchQuery,
    reset,
  } = useRecordingStore()

  useEffect(() => {
    reset()
  }, [courseSlug, lectureSlug, reset])

  const enabled = Boolean(courseSlug && lectureSlug)

  const { data: lecture } = $api.useQuery(
    'get',
    '/v1/courses/{course_slug}/lectures/{lecture_slug}',
    {
      params: {
        path: { course_slug: courseSlug ?? '', lecture_slug: lectureSlug ?? '' },
      },
    },
    { enabled }
  )

  const {
    data: recording,
    isLoading,
    isError,
  } = $api.useQuery(
    'get',
    '/v1/courses/{course_slug}/lectures/{lecture_slug}/recording',
    {
      params: {
        path: { course_slug: courseSlug ?? '', lecture_slug: lectureSlug ?? '' },
      },
    },
    { enabled, retry: false }
  )

  if (!courseSlug || !lectureSlug) return null

  const handleBack = () => {
    navigate(`/courses/${courseSlug}/lectures/${lectureSlug}`)
  }

  if (isLoading) {
    return (
      <div className="flex h-dvh items-center justify-center text-sm text-muted-foreground">
        {t('common_loading')}
      </div>
    )
  }

  if (isError || !recording) {
    return (
      <div className="flex h-dvh flex-col items-center justify-center gap-3 px-4 text-center">
        <h1 className="text-lg font-semibold text-foreground">{t('recording_not_found_title')}</h1>
        <p className="text-sm text-muted-foreground">{t('recording_not_found_description')}</p>
        <Button size="sm" onClick={handleBack}>
          {t('recording_back_to_lecture')}
        </Button>
      </div>
    )
  }

  // One language for audio, slides, captions and transcript: Quri's display language.
  const locale = resolveRecordingLocale(
    displayLocale,
    recording.availableLocales,
    recording.sourceLocale
  )

  return (
    <RecordingScreen
      lectureTitle={lecture?.title ?? lectureSlug}
      lectureTitleLocale={lecture?.title_locale}
      recording={recording}
      selectedLocale={locale}
      captionMode={captionMode}
      playbackRate={playbackRate}
      searchQuery={searchQuery}
      onBack={handleBack}
      onCaptionModeChange={setCaptionMode}
      onPlaybackRateChange={setPlaybackRate}
      onSearchQueryChange={setSearchQuery}
      startAt={startAt}
      endAt={endAt}
      startAtKey={startAtKey}
    />
  )
}
