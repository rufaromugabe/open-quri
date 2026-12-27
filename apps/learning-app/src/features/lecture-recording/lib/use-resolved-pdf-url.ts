import { useApi } from '@/lib/api-context'

/** スライド参照（PDF の直接 URL / パス、または document ID）を取得可能な PDF URL に解決する。 */
export function useResolvedPdfUrl(documentRef: string | null): string | null {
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
