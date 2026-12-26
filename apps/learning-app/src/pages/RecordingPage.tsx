import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Button } from '@quri/ui/button'
import { RecordingScreen } from '@/components/screen/recording/recording-screen'
import { resolveRecordingLocale, useRecordingStore } from '@/features/lecture-recording'
import { useApi } from '@/lib/api-context'
import { useTranslation } from '@/i18n/messages'
import { useLocaleStore } from '@/stores/localeStore'

export default function RecordingPage() {
  const t = useTranslation()
  const navigate = useNavigate()
  const $api = useApi()
  const displayLocale = useLocaleStore((s) => s.locale)
  const { courseSlug, lectureSlug } = useParams<{
    courseSlug: string
    lectureSlug: string
  }>()

  const {
    selectedLocale,
    selectedSlideLocale,
    captionMode,
    playbackRate,
    followSlides,
    slideViewMode,
    showSourceInline,
    searchQuery,
    setSelectedLocale,
    setSelectedSlideLocale,
    setCaptionMode,
    setPlaybackRate,
    setFollowSlides,
    setSlideViewMode,
    setShowSourceInline,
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

  const effectiveLocale =
    selectedLocale && recording.availableLocales.includes(selectedLocale)
      ? selectedLocale
      : resolveRecordingLocale(displayLocale, recording.availableLocales, recording.sourceLocale)

  const slideLocales = Object.keys(recording.slides?.documents ?? {})
  const effectiveSlideLocale =
    selectedSlideLocale && slideLocales.includes(selectedSlideLocale)
      ? selectedSlideLocale
      : resolveRecordingLocale(effectiveLocale, slideLocales, recording.sourceLocale)

  const handleSelectLocale = (nextLocale: string) => {
    setSelectedLocale(nextLocale)
    if (slideLocales.includes(nextLocale)) {
      setSelectedSlideLocale(nextLocale)
    }
  }

  return (
    <RecordingScreen
      lectureTitle={lecture?.title ?? lectureSlug}
      lectureTitleLocale={lecture?.title_locale}
      recording={recording}
      selectedLocale={effectiveLocale}
      selectedSlideLocale={effectiveSlideLocale}
      captionMode={captionMode}
      playbackRate={playbackRate}
      followSlides={followSlides}
      slideViewMode={slideViewMode}
      showSourceInline={showSourceInline}
      searchQuery={searchQuery}
      onBack={handleBack}
      onSelectLocale={handleSelectLocale}
      onSelectSlideLocale={setSelectedSlideLocale}
      onCaptionModeChange={setCaptionMode}
      onPlaybackRateChange={setPlaybackRate}
      onToggleFollowSlides={setFollowSlides}
      onSlideViewModeChange={setSlideViewMode}
      onToggleShowSourceInline={setShowSourceInline}
      onSearchQueryChange={setSearchQuery}
    />
  )
}
