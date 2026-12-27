import type * as PdfJs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

let pdfjsModule: Promise<typeof PdfJs> | null = null

/** pdf.js は読み込み時に DOMMatrix 等を要求するため、実際にスライドを描くときだけ動的 import する。 */
function loadPdfJs(): Promise<typeof PdfJs> {
  if (!pdfjsModule) {
    pdfjsModule = import('pdfjs-dist').then((mod) => {
      mod.GlobalWorkerOptions.workerSrc = workerUrl
      return mod
    })
  }
  return pdfjsModule
}

export type RenderedSlidePage = HTMLCanvasElement

interface DocEntry {
  promise: Promise<PdfJs.PDFDocumentProxy>
  pages: Map<string, RenderedSlidePage>
  pending: Map<string, Promise<RenderedSlidePage>>
}

const docs = new Map<string, DocEntry>()
const MAX_CACHED_PAGES_PER_DOC = 24

function getDoc(url: string): DocEntry {
  let entry = docs.get(url)
  if (!entry) {
    entry = {
      promise: loadPdfJs().then(
        (pdfjs) => pdfjs.getDocument({ url, withCredentials: false }).promise
      ),
      pages: new Map(),
      pending: new Map(),
    }
    docs.set(url, entry)
  }
  return entry
}

const key = (page: number, width: number) => `${page}@${width}`

/** すでに描画済みのページがあれば同期的に返す（スライド切替を 1 回の drawImage で済ませるため）。 */
export function getCachedSlidePage(
  url: string,
  page: number,
  width: number
): RenderedSlidePage | null {
  return docs.get(url)?.pages.get(key(page, width)) ?? null
}

/** 指定ページを targetWidth（デバイスピクセル）で描画してキャッシュする。 */
export async function renderSlidePage(
  url: string,
  page: number,
  targetWidth: number
): Promise<RenderedSlidePage> {
  const entry = getDoc(url)
  const k = key(page, targetWidth)
  const cached = entry.pages.get(k)
  if (cached) return cached
  const inflight = entry.pending.get(k)
  if (inflight) return inflight

  const task = (async () => {
    const doc = await entry.promise
    const clamped = Math.min(Math.max(1, page), doc.numPages)
    const pdfPage = await doc.getPage(clamped)
    const base = pdfPage.getViewport({ scale: 1 })
    const scale = Math.max(0.1, targetWidth / base.width)
    const viewport = pdfPage.getViewport({ scale })
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(viewport.width))
    canvas.height = Math.max(1, Math.round(viewport.height))
    const ctx = canvas.getContext('2d', { alpha: false })
    if (!ctx) throw new Error('2d context unavailable')
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    await pdfPage.render({ canvas, canvasContext: ctx, viewport }).promise
    entry.pages.set(k, canvas)
    // 古いキャッシュを捨てる（挿入順）
    while (entry.pages.size > MAX_CACHED_PAGES_PER_DOC) {
      const oldest = entry.pages.keys().next().value
      if (oldest === undefined) break
      entry.pages.delete(oldest)
    }
    return canvas
  })()
  entry.pending.set(k, task)
  try {
    return await task
  } finally {
    entry.pending.delete(k)
  }
}

/** 総ページ数。 */
export async function slidePageCount(url: string): Promise<number> {
  const doc = await getDoc(url).promise
  return doc.numPages
}

/** テスト用にキャッシュを破棄する。 */
export function resetSlidePageCache() {
  docs.clear()
}
