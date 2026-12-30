#!/usr/bin/env node
// pnpm fetch:utokyo-slides — 東京大学から元の日本語スライドだけを取得する
import { createHash, randomUUID } from 'node:crypto'
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')

const defaults = {
  destination: resolve(root, 'apps/learning-app/public/utokyo-ocw/slides-ja.pdf'),
  url: 'https://d295f0gnwp171r.cloudfront.net/ocw-files/lecture_files/11483/3876-hJj7L3Le/notes/ja/%E8%AC%9B%E7%BE%A9%E8%B3%87%E6%96%991.pdf?v=2666e7158a4f9ff7985bfde3ed64eb1e2ef961988e4c8c2bf75a0306957db157',
  size: 1101843,
  sha256: '2666e7158a4f9ff7985bfde3ed64eb1e2ef961988e4c8c2bf75a0306957db157',
  fetchImpl: fetch,
}

class DownloadError extends Error {}

export async function fetchSlides(options = {}) {
  const { destination, url, size, sha256, fetchImpl } = {
    ...defaults,
    ...options,
  }
  const matches = (data) =>
    data.length === size && createHash('sha256').update(data).digest('hex') === sha256
  const changed = () =>
    new DownloadError(
      'The UTokyo slides file has changed (size or SHA-256 does not match). Nothing was saved; open the slides on https://ch.u-tokyo.ac.jp/content/?id=szHdNqAZYFUd'
    )

  try {
    if (matches(readFileSync(destination))) return 'skipped'
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
  }

  const chunks = []
  let received = 0
  try {
    const response = await fetchImpl(url, {
      method: 'GET',
      signal: AbortSignal.timeout(60000),
    })
    if (!response.ok) {
      await response.body?.cancel()
      throw new DownloadError(
        `Could not download the UTokyo slides (HTTP ${response.status}). Nothing was saved.`
      )
    }
    if (response.body) {
      for await (const chunk of response.body) {
        received += chunk.length
        if (received > size) throw changed()
        chunks.push(chunk)
      }
    }
  } catch (error) {
    if (error instanceof DownloadError) throw error
    throw new DownloadError(
      'Could not download the UTokyo slides. Check your internet connection and try again. Nothing was saved.'
    )
  }

  const data = Buffer.concat(chunks)
  if (!matches(data)) throw changed()

  mkdirSync(dirname(destination), { recursive: true })
  const temp = `${destination}.${randomUUID()}.tmp`
  try {
    writeFileSync(temp, data, { flag: 'wx' })
    renameSync(temp, destination)
  } finally {
    rmSync(temp, { force: true })
  }
  return 'downloaded'
}

export async function run(options = {}, output = console) {
  try {
    const result = await fetchSlides(options)
    output.log(
      result === 'skipped'
        ? 'UTokyo slides are already downloaded and verified. Skipping download.'
        : 'UTokyo slides downloaded and verified. Reload the lecture page to open them.'
    )
    return 0
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    output.error(
      error instanceof DownloadError
        ? message
        : `Could not save the UTokyo slides: ${message.replace(/\s+/g, ' ')}`
    )
    return 1
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = await run()
}
