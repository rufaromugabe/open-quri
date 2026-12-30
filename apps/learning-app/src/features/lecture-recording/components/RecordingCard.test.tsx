import { describe, it, expect, vi, afterEach } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { useLocaleStore } from '@/stores/localeStore'
import en from '@/i18n/locales/en.json'
import ja from '@/i18n/locales/ja.json'
import es from '@/i18n/locales/es.json'
import fr from '@/i18n/locales/fr.json'
import ar from '@/i18n/locales/ar.json'
import hi from '@/i18n/locales/hi.json'
import { RecordingCard } from './RecordingCard'

const cases = [
  ['en', en, 'Lecture recording', 'Watch this lecture in your language.'],
  ['ja', ja, '講義録画', 'この講義を自分の言語で視聴できます。'],
  ['es', es, 'Grabación de la clase', 'Mira esta clase en tu idioma.'],
  ['fr', fr, 'Enregistrement du cours', 'Regardez ce cours dans votre langue.'],
  ['ar', ar, 'تسجيل المحاضرة', 'شاهد هذه المحاضرة بلغتك.'],
  ['hi', hi, 'लेक्चर रिकॉर्डिंग', 'यह लेक्चर अपनी भाषा में देखें।'],
] as const

describe('RecordingCard', () => {
  afterEach(() => useLocaleStore.setState({ locale: 'ja' }))

  it.each(cases)(
    'shows the same simple recording card in %s',
    (locale, dict, title, description) => {
      useLocaleStore.setState({ locale })
      const onOpen = vi.fn()
      render(<RecordingCard duration={3600} onOpen={onOpen} />)

      const card = screen.getByRole('region', { name: title })
      expect(within(card).getByRole('heading', { name: title })).toBeInTheDocument()
      expect(card).toHaveTextContent(description)
      expect(card).toHaveTextContent(dict.recording_duration_minutes.replace('{minutes}', '60'))
      fireEvent.click(within(card).getByRole('button', { name: dict.recording_card_open }))
      expect(onOpen).toHaveBeenCalledTimes(1)

      const labels = Array.from(card.querySelectorAll('*'))
        .flatMap((el) => [
          el.getAttribute('aria-label'),
          el.getAttribute('aria-description'),
          el.getAttribute('title'),
          el.getAttribute('alt'),
        ])
        .filter(Boolean)
      const all = [card.getAttribute('aria-label'), card.textContent, ...labels].join(' ')
      expect(all).not.toMatch(
        /dub|transcri|translat|slide|multilingual|吹替|吹き替え|文字起こし|翻訳|対訳|スライド|多言語|doblad|transcrip|doblaje|doubl|tradu|دبلجة|مترجم|ترجمة|बहुभाषी|डब|ट्रांसक्रिप्ट|अनुवाद/i
      )
    }
  )
})
