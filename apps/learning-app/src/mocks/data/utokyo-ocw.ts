// ライブサイトの utokyo-ocw-data-mining（実際の録画あり）とは別のモック用コース
export const UTOKYO_COURSE = 'utokyo-ocw-data-mining-2018'
export const UTOKYO_LECTURE = 'unit-1-4'
export const UTOKYO_SLIDES_ID = `${UTOKYO_COURSE}-${UTOKYO_LECTURE}-slides`
export const UTOKYO_SLIDES_PATH = '/utokyo-ocw/slides-ja.pdf'

export const utokyoMaterials = [
  {
    suffix: 'video',
    title: "Lecture video (plays on UTokyo's site)",
    document_type: 'link' as const,
    external_url: 'https://ch.u-tokyo.ac.jp/content/?id=7SGw5dQIbeGr',
  },
  {
    suffix: 'slides',
    title: "Japanese slides (opens on UTokyo's site)",
    document_type: 'link' as const,
    external_url: 'https://ch.u-tokyo.ac.jp/content/?id=szHdNqAZYFUd',
  },
  {
    suffix: 'source',
    title: 'Prof. Junichiro Mori – UTokyo OCW',
    document_type: 'link' as const,
    external_url: 'https://ch.u-tokyo.ac.jp/series/?id=pwtVla8GhGge',
  },
  {
    suffix: 'license',
    title: 'Slides licence: CC BY-NC-ND 4.0',
    document_type: 'link' as const,
    external_url: 'https://creativecommons.org/licenses/by-nc-nd/4.0/',
  },
]

type MaterialFields = {
  id: string
  title: string
  document_type: string
  file_type: unknown
  content_url: string | null
  external_url: string | null
}

export async function withLocalUTokyoSlides<T extends MaterialFields>(
  materials: T[],
  request: Request
): Promise<T[]> {
  if (!materials.some((m) => m.id === UTOKYO_SLIDES_ID)) return materials
  try {
    const response = await fetch(new URL(UTOKYO_SLIDES_PATH, request.url), {
      method: 'HEAD',
      cache: 'no-store',
    })
    // 未取得の場合、Vite は HTML を返すことがある
    if (
      !response.ok ||
      !(response.headers.get('content-type') ?? '').includes('application/pdf') ||
      response.headers.get('content-length') !== '1101843'
    ) {
      return materials
    }
  } catch {
    return materials
  }
  return materials.map((m) =>
    m.id === UTOKYO_SLIDES_ID
      ? {
          ...m,
          title: 'Japanese slides',
          document_type: 'file',
          file_type: 'pdf',
          content_url: UTOKYO_SLIDES_PATH,
          external_url: null,
        }
      : m
  )
}
