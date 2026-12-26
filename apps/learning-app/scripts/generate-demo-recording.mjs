#!/usr/bin/env node
/**
 * Zero-key generator for local demo recording assets under public/demo-recording/.
 * Generates short synthetic test videos using ffmpeg and localized synthetic slide
 * PDFs (slides-{locale}.pdf) via generate-demo-slides.py (no course data, no API keys).
 */
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(__dirname, '../public/demo-recording')
mkdirSync(outDir, { recursive: true })

const tracks = [
  { file: 'original-ja.mp4', color: '0x1e293b', freq: 440 },
  { file: 'dubbed-en.mp4', color: '0x0f172a', freq: 523 },
  { file: 'dubbed-es.mp4', color: '0x172554', freq: 554 },
  { file: 'dubbed-fr.mp4', color: '0x1e1b4b', freq: 587 },
  { file: 'dubbed-ar.mp4', color: '0x064e3b', freq: 622 },
  { file: 'dubbed-hi.mp4', color: '0x451a03', freq: 659 },
]

for (const { file, color, freq } of tracks) {
  const target = resolve(outDir, file)
  execFileSync(
    'ffmpeg',
    [
      '-y',
      '-f',
      'lavfi',
      '-i',
      `color=c=${color}:s=640x360:d=96:r=10`,
      '-f',
      'lavfi',
      '-i',
      `sine=frequency=${freq}:duration=96`,
      '-af',
      'volume=0.05',
      '-c:v',
      'libx264',
      '-pix_fmt',
      'yuv420p',
      '-c:a',
      'aac',
      '-shortest',
      target,
    ],
    { stdio: 'ignore' }
  )
  console.log('Generated', target)
}

// 言語ごとの合成デモスライド（ja/en/es/fr/ar/hi）。PyMuPDF が無ければ動画だけ生成して案内する。
try {
  execFileSync('python3', [resolve(__dirname, 'generate-demo-slides.py'), outDir], {
    stdio: 'inherit',
  })
} catch {
  console.warn(
    'Skipped localized demo slides: install PyMuPDF (pip install pymupdf) and rerun, ' +
      'or run: python3 apps/learning-app/scripts/generate-demo-slides.py'
  )
}
