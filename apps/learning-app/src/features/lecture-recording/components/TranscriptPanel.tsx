import { useEffect, useMemo, useRef, useState } from 'react'
import { FileText, Search, Sparkles } from 'lucide-react'
import { Button } from '@quri/ui/button'
import { Badge } from '@quri/ui/badge'
import { Input } from '@quri/ui/input'
import { useTranslation } from '@/i18n/messages'
import type { RecordingTranscriptLine } from '../types'
import { getLocaleNativeLabel, getLocaleTextDirection, resolveLineText } from '../lib/locale'
import { activeLineIndex, revealScrollTop } from '../lib/transcript-sync'
import { formatTime } from '../lib/playback'

export interface TranscriptPanelProps {
  lines: readonly RecordingTranscriptLine[]
  selectedLocale: string
  sourceLocale: string
  currentTime: number
  showSourceInline: boolean
  searchQuery: string
  onToggleShowSourceInline: (show: boolean) => void
  onSearchQueryChange: (query: string) => void
  onSeekToLine: (line: RecordingTranscriptLine) => void
  onSelectSlidePage: (page: number) => void
}

/** 動画再生に追従する多言語対訳文字起こしパネル（RTL・原文展開・スライド連動対応）。 */
export function TranscriptPanel({
  lines,
  selectedLocale,
  sourceLocale,
  currentTime,
  showSourceInline,
  searchQuery,
  onToggleShowSourceInline,
  onSearchQueryChange,
  onSeekToLine,
  onSelectSlidePage,
}: TranscriptPanelProps) {
  const t = useTranslation()
  const listRef = useRef<HTMLDivElement>(null)
  const rowRefs = useRef<Map<number, HTMLDivElement>>(new Map())
  const [revealedIdx, setRevealedIdx] = useState<Set<number>>(() => new Set())

  const activeIdx = activeLineIndex(lines, currentTime)
  const activeLineId = activeIdx !== null ? (lines[activeIdx]?.idx ?? null) : null

  const filteredLines = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return lines
    return lines.filter((line) => {
      const primary = resolveLineText(line, selectedLocale, sourceLocale).text.toLowerCase()
      const source = (line.text[sourceLocale] ?? '').toLowerCase()
      return primary.includes(q) || source.includes(q) || line.speaker.toLowerCase().includes(q)
    })
  }, [lines, searchQuery, selectedLocale, sourceLocale])

  const scrollTargetId = searchQuery.trim().length === 0 ? activeLineId : null
  useEffect(() => {
    const scrollRowIntoList = (
      list: HTMLDivElement | null,
      rows: Map<number, HTMLDivElement>,
      targetId: number | null
    ) => {
      const row = targetId !== null ? rows.get(targetId) : undefined
      if (!list || !row) return
      // offsetTop は offsetParent（ページ側の祖先）基準になり得るので、スクロール領域自身からの相対位置を使う。
      const rowTop =
        row.getBoundingClientRect().top -
        list.getBoundingClientRect().top +
        list.scrollTop -
        list.clientTop
      const nextTop = revealScrollTop(rowTop, row.offsetHeight, list.scrollTop, list.clientHeight)
      if (nextTop !== null) list.scrollTop = nextTop
    }
    scrollRowIntoList(listRef.current, rowRefs.current, scrollTargetId)
  }, [scrollTargetId])

  const toggleRowReveal = (idx: number) => {
    setRevealedIdx((prev) => {
      const next = new Set(prev)
      if (next.has(idx)) next.delete(idx)
      else next.add(idx)
      return next
    })
  }

  const isDifferentFromSource = selectedLocale !== sourceLocale
  const sourceDir = getLocaleTextDirection(sourceLocale)

  return (
    <section
      aria-label={t('recording_transcript_title')}
      className="flex min-h-0 flex-1 flex-col rounded-xl border border-border bg-card overflow-hidden"
    >
      {/* ヘッダ: 検索 + 原文一括表示トグル */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
        <div className="relative flex-1 min-w-[160px]">
          <Search className="pointer-events-none absolute start-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder={t('recording_transcript_search_placeholder')}
            aria-label={t('recording_transcript_search_placeholder')}
            className="h-8 ps-8 text-xs"
          />
        </div>
        {isDifferentFromSource && (
          <Button
            type="button"
            size="sm"
            variant={showSourceInline ? 'secondary' : 'outline'}
            onClick={() => onToggleShowSourceInline(!showSourceInline)}
            className="h-8 text-xs shrink-0"
          >
            {showSourceInline ? t('recording_hide_original') : t('recording_show_original')} (
            {getLocaleNativeLabel(sourceLocale)})
          </Button>
        )}
      </div>

      {/* 行リスト */}
      <div
        ref={listRef}
        className="relative min-h-0 flex-1 overflow-y-auto divide-y divide-border/60"
      >
        {filteredLines.length === 0 ? (
          <p className="p-6 text-center text-sm text-muted-foreground">
            {t('recording_transcript_empty')}
          </p>
        ) : (
          filteredLines.map((line) => {
            const resolved = resolveLineText(line, selectedLocale, sourceLocale)
            const sourceText = line.text[sourceLocale] ?? ''
            const isActive = line.idx === activeLineId
            const showOriginalRow =
              isDifferentFromSource &&
              sourceText.length > 0 &&
              (showSourceInline || revealedIdx.has(line.idx))

            return (
              <div
                key={line.idx}
                ref={(el) => {
                  if (el) rowRefs.current.set(line.idx, el)
                  else rowRefs.current.delete(line.idx)
                }}
                data-active={isActive ? 'true' : 'false'}
                className={
                  isActive
                    ? 'bg-primary/10 px-3 py-2.5 transition-colors'
                    : 'px-3 py-2.5 hover:bg-muted/40 transition-colors'
                }
              >
                <div className="mb-1 flex flex-wrap items-center justify-between gap-1.5">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <button
                      type="button"
                      onClick={() => onSeekToLine(line)}
                      className="font-mono tabular-nums font-medium text-primary hover:underline"
                    >
                      {formatTime(line.start)}
                    </button>
                    <span className="font-medium text-foreground/80">{line.speaker}</span>
                    {resolved.isMachineTranslated && (
                      <Badge variant="outline" className="h-5 gap-1 px-1.5 text-[10px]">
                        <Sparkles className="size-2.5" />
                        {t('recording_machine_translated_badge')}
                      </Badge>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    {line.slidePage !== null && (
                      <button
                        type="button"
                        onClick={() => onSelectSlidePage(line.slidePage!)}
                        className="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2 py-0.5 text-[11px] text-secondary-foreground hover:bg-accent transition-colors"
                      >
                        <FileText className="size-3" />
                        {t('recording_slide_page_chip', { page: line.slidePage })}
                      </button>
                    )}
                    {isDifferentFromSource && sourceText.length > 0 && !showSourceInline && (
                      <button
                        type="button"
                        onClick={() => toggleRowReveal(line.idx)}
                        className="text-[11px] text-muted-foreground hover:text-foreground underline-offset-2 hover:underline"
                      >
                        {revealedIdx.has(line.idx)
                          ? t('recording_hide_original')
                          : t('recording_show_original')}
                      </button>
                    )}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => onSeekToLine(line)}
                  lang={resolved.locale}
                  dir={resolved.direction}
                  className="block w-full text-start text-sm leading-relaxed text-foreground"
                >
                  {resolved.text}
                </button>

                {showOriginalRow && (
                  <p
                    lang={sourceLocale}
                    dir={sourceDir}
                    className="mt-1.5 rounded-md bg-muted/50 px-2.5 py-1.5 text-xs leading-relaxed text-muted-foreground"
                  >
                    <span className="me-1.5 font-semibold text-foreground/70">
                      {getLocaleNativeLabel(sourceLocale)}:
                    </span>
                    {sourceText}
                  </p>
                )}
              </div>
            )
          })
        )}
      </div>
    </section>
  )
}
