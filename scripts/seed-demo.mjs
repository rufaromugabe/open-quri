#!/usr/bin/env node
/**
 * pnpm seed — install the committed Apache-2.0 demo recording.
 *
 * Copies seed/demo-recording/ (original synthetic video, dubbed tracks, slide
 * PDFs, recording.json) into:
 *   - apps/learning-app/public/demo-recording/          (mock mode, pnpm dev:mock)
 *   - apps/demo-api/data/recordings/openquri-demo/demo-lecture/  (local demo-api)
 *
 * No network and no API keys. Existing files are overwritten so re-running is safe.
 * With --if-missing, nothing is copied when the mock assets are already in place
 * (used by the dev scripts on startup).
 */
import { cpSync, existsSync, mkdirSync, readdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const src = resolve(root, 'seed/demo-recording')
const targets = [
  resolve(root, 'apps/learning-app/public/demo-recording'),
  resolve(root, 'apps/demo-api/data/recordings/openquri-demo/demo-lecture'),
]

if (!existsSync(resolve(src, 'recording.json'))) {
  console.error(`Seed data not found: ${src}`)
  process.exit(1)
}

const ifMissing = process.argv.includes('--if-missing')
const mockDir = targets[0]
if (ifMissing && existsSync(resolve(mockDir, 'original-ja.mp4')) && existsSync(resolve(mockDir, 'slides-ja.pdf'))) {
  process.exit(0)
}

for (const dest of targets) {
  mkdirSync(dest, { recursive: true })
  for (const name of readdirSync(src)) {
    cpSync(resolve(src, name), resolve(dest, name))
  }
  console.log(`Seeded ${dest}`)
}
console.log('Demo course: /courses/openquri-demo/lectures/demo-lecture')
