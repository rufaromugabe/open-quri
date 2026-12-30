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
  requested?: boolean
  pages: Map<string, RenderedSlidePage>
  pending: Map<string, Promise<RenderedSlidePage>>
}

const docs = new Map<string, DocEntry>()
const pageImages = new Map<string, Promise<HTMLImageElement | null>>()

function getEntry(url: string): DocEntry {
  let entry = docs.get(url)
  if (!entry) {
    entry = {
      promise: Promise.reject(new Error('pdf not requested')),
      pages: new Map(),
      pending: new Map(),
    }
    entry.promise.catch(() => undefined)
    docs.set(url, entry)
  }
  return entry
}

/** Optional per-page image beside the PDF: slides-en.pdf -> slides-en/36.jpg */
function pageImageUrl(url: string, page: number): string | null {
  const clean = url.split(/[?#]/)[0] ?? url
  if (!clean.toLowerCase().endsWith('.pdf')) return null
  return clean.slice(0, -4) + '/' + page + '.jpg'
}

type PageImageResult =
  | { kind: 'ok'; image: HTMLImageElement }
  | { kind: 'missing' }
  | { kind: 'error' }

function decodeImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image()
    img.onload = () => resolve(img.naturalWidth > 0 ? img : null)
    img.onerror = () => resolve(null)
    img.src = src
  })
}

/** Fetch one page image. A slow response is not a failure; only 404/410 means the image is missing. */
async function fetchPageImage(src: string): Promise<PageImageResult> {
  let response: Response
  try {
    response = await fetch(src, { credentials: 'same-origin' })
  } catch {
    return { kind: 'error' }
  }
  if (response.status === 404 || response.status === 410) {
    void response.body?.cancel().catch(() => undefined)
    return { kind: 'missing' }
  }
  if (!response.ok) {
    void response.body?.cancel().catch(() => undefined)
    return { kind: 'error' }
  }
  try {
    const blob = await response.blob()
    const objectUrl = URL.createObjectURL(blob)
    const image = await decodeImage(objectUrl)
    URL.revokeObjectURL(objectUrl)
    return image ? { kind: 'ok', image } : { kind: 'error' }
  } catch {
    return { kind: 'error' }
  }
}

async function loadPageImage(url: string, page: number): Promise<HTMLImageElement | null> {
  const src = pageImageUrl(url, page)
  if (!src) return null
  const hit = pageImages.get(src)
  if (hit) return hit
  const task = (async () => {
    const first = await fetchPageImage(src)
    let result = first
    if (first.kind !== 'ok') {
      const retry = await fetchPageImage(src)
      if (retry.kind === 'ok') result = retry
      else if (first.kind === 'missing' && retry.kind === 'missing') result = { kind: 'missing' }
      else result = { kind: 'error' }
    }
    if (result.kind === 'ok') return result.image
    if (result.kind === 'missing') return null
    throw new Error('slide image unavailable')
  })()
  pageImages.set(src, task)
  try {
    return await task
  } catch (error) {
    pageImages.delete(src)
    throw error
  }
}

/** Source pixel width of each page drawn from a small page image (not from the PDF). */
const imageWidths = new WeakMap<RenderedSlidePage, number>()

/** Source width of a page drawn from its page image, or null when it came from the PDF. */
export function slidePageImageWidth(page: RenderedSlidePage): number | null {
  return imageWidths.get(page) ?? null
}

const sharpPages = new Map<string, Promise<RenderedSlidePage | null>>()
const sharpMissing = new Set<string>()

/** Optional sharper copy of a page image: slides-en.pdf page 3 -> slides-en/sharp/3.jpg */
function sharpImageUrl(url: string, page: number): string | null {
  const src = pageImageUrl(url, page)
  if (!src) return null
  const cut = src.lastIndexOf('/')
  return src.slice(0, cut) + '/sharp/' + src.slice(cut + 1)
}

/** Sharper copy of a page already on screen, or null. Never loads the PDF or throws. */
export function loadSharpSlidePage(url: string, page: number): Promise<RenderedSlidePage | null> {
  const src = sharpImageUrl(url, page)
  if (!src || sharpMissing.has(src)) return Promise.resolve(null)
  const k = src
  const hit = sharpPages.get(k)
  if (hit) return hit
  const task = (async () => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const result = await fetchPageImage(src)
      if (result.kind === 'ok') {
        if (result.image.naturalWidth <= 0) return null
        return canvasFromImage(result.image, result.image.naturalWidth)
      }
      if (result.kind === 'missing') {
        sharpMissing.add(src)
        return null
      }
    }
    return null
  })().catch(() => null)
  sharpPages.set(k, task)
  void task.then((value) => {
    if (!value) sharpPages.delete(k)
  })
  return task
}

const sharpPdfPages = new Map<string, Promise<RenderedSlidePage | null>>()

/** PDF render of a page at targetWidth, used only to sharpen a page already on screen. Never throws. */
export function renderSharpPdfPage(
  url: string,
  page: number,
  targetWidth: number
): Promise<RenderedSlidePage | null> {
  const k = key(page, targetWidth) + '@' + url
  const hit = sharpPdfPages.get(k)
  if (hit) return hit
  const task = (async () => {
    const entry = getDoc(url)
    const doc = await entry.promise
    const clamped = Math.min(Math.max(1, page), doc.numPages)
    const pdfPage = await doc.getPage(clamped)
    const base = pdfPage.getViewport({ scale: 1 })
    const viewport = pdfPage.getViewport({ scale: Math.max(0.1, targetWidth / base.width) })
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(viewport.width))
    canvas.height = Math.max(1, Math.round(viewport.height))
    const ctx = canvas.getContext('2d', { alpha: false })
    if (!ctx) return null
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    await pdfPage.render({ canvas, canvasContext: ctx, viewport }).promise
    return canvas
  })().catch(() => null)
  sharpPdfPages.set(k, task)
  void task.then((value) => {
    if (!value) sharpPdfPages.delete(k)
  })
  return task
}

function canvasFromImage(img: HTMLImageElement, targetWidth: number): RenderedSlidePage {
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(targetWidth))
  canvas.height = Math.max(1, Math.round(img.naturalHeight * (canvas.width / img.naturalWidth)))
  const ctx = canvas.getContext('2d', { alpha: false })
  if (!ctx) throw new Error('2d context unavailable')
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
  return canvas
}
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
  const entry = getEntry(url)
  const k = key(page, targetWidth)
  const cached = entry.pages.get(k)
  if (cached) return cached
  const inflight = entry.pending.get(k)
  if (inflight) return inflight

  const task = (async () => {
    const image = await loadPageImage(url, page)
    if (image) {
      const canvas = canvasFromImage(image, targetWidth)
      imageWidths.set(canvas, image.naturalWidth)
      entry.pages.set(k, canvas)
      return canvas
    }
    if (!entry.requested) {
      entry.requested = true
      entry.promise = loadPdfJs().then(
        (pdfjs) => pdfjs.getDocument({ url, withCredentials: false }).promise
      )
    }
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
  sharpPages.clear()
  sharpMissing.clear()
  sharpPdfPages.clear()
}
