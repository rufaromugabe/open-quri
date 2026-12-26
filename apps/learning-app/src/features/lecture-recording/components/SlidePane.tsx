import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Columns2, Square, Link2 } from 'lucide-react'
import type { PdfViewerHandle } from '@quri/material-viewer'
import { Button } from '@quri/ui/button'
import { Switch } from '@quri/ui/switch'
import { Badge } from '@quri/ui/badge'
import { useApi } from '@/lib/api-context'
import { useTranslation } from '@/i18n/messages'
import type { RecordingSlides, SlideViewMode } from '../types'
import { getLocaleNativeLabel, resolveSlideDocument } from '../lib/locale'

const LazyPdfViewer = lazy(() =>
  import('@quri/material-viewer').then((mod) => ({ default: mod.PdfViewer }))
)

export interface SlidePaneProps {
  slides: RecordingSlides | null
  selectedSlideLocale: string
  sourceLocale: string
  currentPage: number
  followSlides: boolean
  slideViewMode: SlideViewMode
  onSelectSlideLocale: (locale: string) => void
  onToggleFollowSlides: (follow: boolean) => void
  onSlideViewModeChange: (mode: SlideViewMode) => void
  onPageChange: (page: number) => void
}

const DEMO_SLIDES_FALLBACK_URL = '/sample_landscape.pdf'

function useResolvedPdfUrl(documentRef: string | null): string | null {
  const $api = useApi()
  const isDirectUrl =
    documentRef !== null &&
    (documentRef.startsWith('/') ||
      documentRef.startsWith('http://') ||
      documentRef.startsWith('https://'))

  const { data } = $api.useQuery(
    'get',
    '/v1/documents/{document_id}',
    { params: { path: { document_id: documentRef ?? '' } } },
    { enabled: documentRef !== null && !isDirectUrl }
  )

  if (documentRef === null) return null
  if (isDirectUrl) return documentRef
  return data?.content_url ?? null
}

function SingleSlideDeck({
  documentRef,
  locale,
  page,
  autoSyncPage,
  onPageChange,
}: {
  documentRef: string | null
  locale: string
  page: number
  autoSyncPage: number | null
  onPageChange: (page: number) => void
}) {
  const t = useTranslation()
  const viewerRef = useRef<PdfViewerHandle>(null)
  const pdfUrl = useResolvedPdfUrl(documentRef)
  const [totalPages, setTotalPages] = useState<number | null>(null)
  const [failedUrl, setFailedUrl] = useState<string | null>(null)
  // 生成されていないデモ用スライド（/demo-recording/slides-*.pdf）は同梱サンプル PDF にフォールバックする。
  const [fallbackFromUrl, setFallbackFromUrl] = useState<string | null>(null)
  const usingFallback =
    pdfUrl !== null && fallbackFromUrl === pdfUrl && pdfUrl !== DEMO_SLIDES_FALLBACK_URL
  const displayUrl = usingFallback ? DEMO_SLIDES_FALLBACK_URL : pdfUrl
  const loadError = displayUrl !== null && failedUrl === displayUrl

  useEffect(() => {
    const sync = (handle: PdfViewerHandle | null, target: number | null) => {
      if (handle && target !== null) handle.goToPage(target)
    }
    sync(viewerRef.current, autoSyncPage)
  }, [autoSyncPage, displayUrl])

  if (!displayUrl || loadError) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center text-sm text-muted-foreground">
        <Badge variant="outline">{getLocaleNativeLabel(locale)}</Badge>
        <p>{t('recording_slides_unavailable')}</p>
        <p className="text-xs font-mono">{t('recording_slide_page_chip', { page })}</p>
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between border-b border-border/60 bg-muted/30 px-3 py-1.5 text-xs">
        <Badge variant="secondary" className="text-[11px]">
          {getLocaleNativeLabel(locale)}
        </Badge>
        <span className="font-mono tabular-nums text-muted-foreground" dir="ltr">
          {page} / {totalPages ?? '?'}
        </span>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        <Suspense
          fallback={
            <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
              {t('common_loading')}
            </div>
          }
        >
          <LazyPdfViewer
            ref={viewerRef}
            mode="full"
            url={displayUrl}
            totalPages={totalPages ?? undefined}
            onLoadSuccess={(numPages) => setTotalPages(numPages)}
            onPageChange={onPageChange}
            onError={() => {
              if (
                !usingFallback &&
                pdfUrl !== null &&
                pdfUrl.startsWith('/demo-recording/slides-') &&
                pdfUrl !== DEMO_SLIDES_FALLBACK_URL
              ) {
                setFallbackFromUrl(pdfUrl)
                return
              }
              setFailedUrl(displayUrl)
            }}
          />
        </Suspense>
      </div>
    </div>
  )
}

/** 録画と連動するスライド PDF ペイン。任意言語の切替と原文との並列表示（Side by side）を提供する。 */
export function SlidePane({
  slides,
  selectedSlideLocale,
  sourceLocale,
  currentPage,
  followSlides,
  slideViewMode,
  onSelectSlideLocale,
  onToggleFollowSlides,
  onSlideViewModeChange,
  onPageChange,
}: SlidePaneProps) {
  const t = useTranslation()
  const documents = slides?.documents ?? {}
  const slideLocales = Object.keys(documents)

  const primary = resolveSlideDocument(documents, selectedSlideLocale, sourceLocale)
  const sourceDoc = documents[sourceLocale] ?? null
  const canSideBySide = primary !== null && sourceDoc !== null && primary.locale !== sourceLocale
  const autoSyncPage = followSlides && currentPage >= 1 ? currentPage : null

  return (
    <section
      aria-label={t('recording_slides_title')}
      className="flex h-full min-h-0 flex-col rounded-xl border border-border bg-card overflow-hidden"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-foreground">
            {t('recording_slides_title')}
          </span>
          {slideLocales.length > 0 && (
            <select
              aria-label={t('recording_slides_language_label')}
              value={primary?.locale ?? selectedSlideLocale}
              onChange={(e) => onSelectSlideLocale(e.target.value)}
              className="rounded-md border border-border bg-background px-2 py-1 text-xs text-foreground"
            >
              {slideLocales.map((code) => (
                <option key={code} value={code}>
                  {getLocaleNativeLabel(code)}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer">
            <Link2 className="size-3.5" />
            <span>{t('recording_slides_follow')}</span>
            <Switch
              checked={followSlides}
              onCheckedChange={onToggleFollowSlides}
              aria-label={t('recording_slides_follow')}
            />
          </label>

          {canSideBySide && (
            <div className="inline-flex items-center rounded-md border border-border p-0.5">
              <Button
                type="button"
                size="sm"
                variant={slideViewMode === 'single' ? 'secondary' : 'ghost'}
                onClick={() => onSlideViewModeChange('single')}
                className="h-6 px-2 text-xs gap-1"
              >
                <Square className="size-3" />
                {t('recording_slides_single')}
              </Button>
              <Button
                type="button"
                size="sm"
                variant={slideViewMode === 'side-by-side' ? 'secondary' : 'ghost'}
                onClick={() => onSlideViewModeChange('side-by-side')}
                className="h-6 px-2 text-xs gap-1"
              >
                <Columns2 className="size-3" />
                {t('recording_slides_side_by_side')}
              </Button>
            </div>
          )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-hidden">
        {slideViewMode === 'side-by-side' && canSideBySide && primary ? (
          <div className="grid h-full min-h-0 grid-cols-1 divide-y md:grid-cols-2 md:divide-x md:divide-y-0 divide-border">
            <SingleSlideDeck
              documentRef={primary.documentRef}
              locale={primary.locale}
              page={currentPage}
              autoSyncPage={autoSyncPage}
              onPageChange={onPageChange}
            />
            <SingleSlideDeck
              documentRef={sourceDoc}
              locale={sourceLocale}
              page={currentPage}
              autoSyncPage={autoSyncPage}
              onPageChange={onPageChange}
            />
          </div>
        ) : (
          <SingleSlideDeck
            documentRef={primary?.documentRef ?? null}
            locale={primary?.locale ?? selectedSlideLocale}
            page={currentPage}
            autoSyncPage={autoSyncPage}
            onPageChange={onPageChange}
          />
        )}
      </div>
    </section>
  )
}
