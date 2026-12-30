import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { materialsHandlers } from './materials'
import { recordingsHandlers } from './recordings'

const course = 'utokyo-ocw-data-mining-2018'
const lecture = `/v1/courses/${course}/lectures/unit-1-4`
const slidesId = `${course}-unit-1-4-slides`
const origin = 'http://localhost:3000'

type Material = {
  id: string
  title: string
  document_type: string
  external_url: string | null
  content_url: string | null
}

const server = setupServer(...materialsHandlers, ...recordingsHandlers)
const json = async (path: string) => (await fetch(origin + path)).json()

describe('UTokyo OCW mock course', () => {
  beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
  beforeEach(() => {
    server.use(
      http.head(`${origin}/utokyo-ocw/slides-ja.pdf`, () => new HttpResponse(null, { status: 404 }))
    )
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('既存デモと並んでコースと講義を表示する', async () => {
    const courses = (await json('/v1/users/me/courses')) as Array<{
      slug: string
      title: string
      lectures: Array<{ slug: string; title: string }>
    }>
    expect(courses.some((c) => c.slug === 'openquri-demo')).toBe(true)
    expect(courses.some((c) => c.slug === 'utokyo-ocw-data-mining')).toBe(false)
    const ocw = courses.find((c) => c.slug === course)
    expect(ocw?.title).toBe('UTokyo OCW: データマイニング入門 2018')
    expect(ocw?.lectures.map((l) => l.title)).toEqual([
      'Unit 1-4: データサイエンスとは (Data Science)',
    ])
    expect(await json(lecture)).toMatchObject({ slug: 'unit-1-4', is_quiz_available: false })
  })

  it('未取得なら動画・スライド・出典・ライセンスを外部ページへのリンクとして返す', async () => {
    const materials = (await json(`${lecture}/materials`)) as Material[]
    expect(materials.map((m) => [m.document_type, m.external_url])).toEqual([
      ['link', 'https://ch.u-tokyo.ac.jp/content/?id=7SGw5dQIbeGr'],
      ['link', 'https://ch.u-tokyo.ac.jp/content/?id=szHdNqAZYFUd'],
      ['link', 'https://ch.u-tokyo.ac.jp/series/?id=pwtVla8GhGge'],
      ['link', 'https://creativecommons.org/licenses/by-nc-nd/4.0/'],
    ])
    expect(materials[0]!.title).toContain("UTokyo's site")
    expect(materials[2]!.title).toContain('Prof. Junichiro Mori')
    expect(materials[3]!.title).toContain('CC BY-NC-ND 4.0')
  })

  it('Vite が HTML を返す場合も UTokyo のページへのリンクにする', async () => {
    server.use(
      http.head(
        `${origin}/utokyo-ocw/slides-ja.pdf`,
        () => new HttpResponse(null, { headers: { 'Content-Type': 'text/html' } })
      )
    )
    expect(await json(`/v1/materials/${slidesId}`)).toMatchObject({
      document_type: 'link',
      content_url: null,
    })
  })

  it('取得済みなら一覧・教材詳細・ドキュメント詳細がローカル PDF を返す', async () => {
    server.use(
      http.head(
        `${origin}/utokyo-ocw/slides-ja.pdf`,
        () =>
          new HttpResponse(null, {
            headers: { 'Content-Type': 'application/pdf', 'Content-Length': '1101843' },
          })
      )
    )
    const materials = (await json(`${lecture}/materials`)) as Material[]
    expect(materials.find((m) => m.id === slidesId)).toMatchObject({
      document_type: 'file',
      external_url: null,
    })
    for (const path of [`/v1/materials/${slidesId}`, `/v1/documents/${slidesId}-ja`]) {
      expect(await json(path)).toMatchObject({
        document_type: 'file',
        content_url: '/utokyo-ocw/slides-ja.pdf',
      })
    }
  })

  it('ローカル動画がないため録画を返さない', async () => {
    expect((await fetch(`${origin}${lecture}/recording`)).status).toBe(404)
    expect(
      (await fetch(`${origin}/v1/courses/openquri-demo/lectures/demo-lecture/recording`)).status
    ).toBe(200)
  })
})
