import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, test } from 'node:test'
import { fetchSlides, run } from './fetch-utokyo-slides.mjs'

const body = Buffer.from('%PDF-1.4 test')
const sha256 = createHash('sha256').update(body).digest('hex')

let dir, destination, server, url, requests, respond

beforeEach(async () => {
  dir = mkdtempSync(join(tmpdir(), 'utokyo-slides-'))
  destination = join(dir, 'utokyo-ocw', 'slides-ja.pdf')
  requests = []
  respond = (_req, res) => res.end(body)
  server = createServer((req, res) => {
    requests.push(req.method)
    respond(req, res)
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  url = `http://127.0.0.1:${server.address().port}/slides.pdf`
})

afterEach(async () => {
  server.closeAllConnections()
  await new Promise((resolve) => server.close(resolve))
  rmSync(dir, { recursive: true, force: true })
})

const options = () => ({ destination, url, size: body.length, sha256 })

test('downloads with GET and skips a verified file on the next run', async () => {
  assert.equal(await fetchSlides(options()), 'downloaded')
  assert.deepEqual(readFileSync(destination), body)
  assert.equal(await fetchSlides(options()), 'skipped')
  assert.deepEqual(requests, ['GET'])
  assert.deepEqual(readdirSync(join(dir, 'utokyo-ocw')), ['slides-ja.pdf'])
})

test('replaces a damaged local file after verifying the new download', async () => {
  await fetchSlides(options())
  writeFileSync(destination, 'broken')
  assert.equal(await fetchSlides(options()), 'downloaded')
  assert.deepEqual(readFileSync(destination), body)
})

for (const [name, data] of [
  ['wrong size', Buffer.from('short')],
  ['same size but different content', Buffer.from('%PDF-1.4 TEST')],
  ['larger content', Buffer.concat([body, body])],
]) {
  test(`rejects ${name} without leaving a file`, async () => {
    respond = (_req, res) => res.end(data)
    const errors = []
    const code = await run(options(), {
      log() {},
      error: (m) => errors.push(m),
    })
    assert.equal(code, 1)
    assert.equal(errors.length, 1)
    assert.match(errors[0], /changed/)
    assert.deepEqual(
      readdirSync(dir).includes('utokyo-ocw') ? readdirSync(join(dir, 'utokyo-ocw')) : [],
      []
    )
  })
}

test('offline download fails with one line', async () => {
  const errors = []
  const code = await run(
    {
      ...options(),
      fetchImpl: async () => {
        throw new TypeError('fetch failed')
      },
    },
    { log() {}, error: (m) => errors.push(m) }
  )
  assert.equal(code, 1)
  assert.equal(errors.length, 1)
  assert.equal(errors[0].includes('\n'), false)
  assert.match(errors[0], /Could not download/)
  assert.deepEqual(readdirSync(dir), [])
})

test('HTTP error fails and keeps an existing file', async () => {
  await fetchSlides(options())
  writeFileSync(destination, 'previous')
  respond = (_req, res) => {
    res.statusCode = 503
    res.end()
  }
  await assert.rejects(fetchSlides(options()), /HTTP 503/)
  assert.equal(readFileSync(destination, 'utf8'), 'previous')
})

test('interrupted download leaves no partial file', async () => {
  const fetchImpl = async () =>
    new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(body.subarray(0, 3))
          controller.error(new Error('connection lost'))
        },
      })
    )
  await assert.rejects(fetchSlides({ ...options(), fetchImpl }), /Could not download/)
  assert.deepEqual(readdirSync(dir), [])
})
