import type { components } from '@quri/contracts/types'

// Seed demo recording (seed/demo-recording/recording.json) served for the openquri-demo course in mock mode.
export const seededDemoRecording: components['schemas']['LectureRecording'] = {
  sourceLocale: 'ja',
  availableLocales: ['ja', 'en', 'es', 'fr', 'ar', 'hi'],
  duration: 40,
  media: {
    ja: {
      videoUrl: '/demo-recording/original-ja.mp4',
      audioLabel: '日本語（オリジナル）',
      machineTranslated: false,
    },
    en: {
      videoUrl: '/demo-recording/dubbed-en.mp4',
      audioLabel: 'English (dubbed)',
      machineTranslated: true,
    },
    es: {
      videoUrl: '/demo-recording/dubbed-es.mp4',
      audioLabel: 'Español (doblado)',
      machineTranslated: true,
    },
    fr: {
      videoUrl: '/demo-recording/dubbed-fr.mp4',
      audioLabel: 'Français (doublé)',
      machineTranslated: true,
    },
    ar: {
      videoUrl: '/demo-recording/dubbed-ar.mp4',
      audioLabel: 'العربية (مدبلج)',
      machineTranslated: true,
    },
    hi: {
      videoUrl: '/demo-recording/dubbed-hi.mp4',
      audioLabel: 'हिन्दी (डब किया गया)',
      machineTranslated: true,
    },
  },
  slides: {
    materialId: 'openquri-demo-demo-lecture-mat-1',
    documents: {
      ja: '/demo-recording/slides-ja.pdf',
      en: '/demo-recording/slides-en.pdf',
      es: '/demo-recording/slides-es.pdf',
      fr: '/demo-recording/slides-fr.pdf',
      ar: '/demo-recording/slides-ar.pdf',
      hi: '/demo-recording/slides-hi.pdf',
    },
  },
  slideTimeline: [
    {
      start: 0,
      end: 10,
      page: 1,
    },
    {
      start: 10,
      end: 20,
      page: 2,
    },
    {
      start: 20,
      end: 30,
      page: 3,
    },
    {
      start: 30,
      end: 40,
      page: 4,
    },
  ],
  slideRegion: {
    x: 0,
    y: 0,
    width: 1,
    height: 1,
  },
  speakerBox: {
    x: 0.015,
    y: 0.66,
    width: 0.2,
    height: 0.31,
    position: 'bottom-left',
  },
  lines: [
    {
      idx: 0,
      start: 0,
      end: 10,
      speaker: 'Instructor',
      slidePage: 1,
      machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
      text: {
        ja: 'みなさん、こんにちは。今日は、講義の録画を自分の言語で見る方法を紹介します。',
        en: 'Hello everyone. Today I will show how you can watch a lecture recording in your own language.',
        es: 'Hola a todos. Hoy les mostraré cómo ver la grabación de una clase en su propio idioma.',
        fr: "Bonjour à tous. Aujourd'hui, je vais montrer comment regarder l'enregistrement d'un cours dans votre langue.",
        ar: 'مرحباً بالجميع. سأعرض اليوم كيف يمكنكم مشاهدة تسجيل المحاضرة بلغتكم.',
        hi: 'सभी को नमस्कार। आज मैं दिखाऊँगा कि व्याख्यान की रिकॉर्डिंग को अपनी भाषा में कैसे देखें।',
      },
    },
    {
      idx: 1,
      start: 10,
      end: 20,
      speaker: 'Instructor',
      slidePage: 2,
      machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
      text: {
        ja: 'コースの教材には、講義録画へのリンクが載っています。そのリンクから録画を読み込みます。',
        en: 'The course materials include a link to the lecture recording. We load the recording from that link.',
        es: 'Los materiales del curso incluyen un enlace a la grabación de la clase. Cargamos la grabación desde ese enlace.',
        fr: "Les supports du cours contiennent un lien vers l'enregistrement. Nous chargeons l'enregistrement à partir de ce lien.",
        ar: 'تتضمن مواد المقرر رابطاً إلى تسجيل المحاضرة. نحمّل التسجيل من ذلك الرابط.',
        hi: 'कोर्स सामग्री में व्याख्यान रिकॉर्डिंग का लिंक होता है। हम उसी लिंक से रिकॉर्डिंग लेते हैं।',
      },
    },
    {
      idx: 2,
      start: 20,
      end: 30,
      speaker: 'Instructor',
      slidePage: 3,
      machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
      text: {
        ja: '表示言語を切り替えると、音声、字幕、スライドがまとめて切り替わります。',
        en: 'When you switch the display language, the audio, captions, and slides change together.',
        es: 'Al cambiar el idioma de visualización, el audio, los subtítulos y las diapositivas cambian a la vez.',
        fr: "Quand vous changez la langue d'affichage, l'audio, les sous-titres et les diapositives changent ensemble.",
        ar: 'عند تغيير لغة العرض، يتغير الصوت والترجمة النصية والشرائح معاً.',
        hi: 'जब आप प्रदर्शन भाषा बदलते हैं, तो ऑडियो, कैप्शन और स्लाइड एक साथ बदल जाते हैं।',
      },
    },
    {
      idx: 3,
      start: 30,
      end: 40,
      speaker: 'Instructor',
      slidePage: 4,
      machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
      text: {
        ja: '文字起こしを検索すると、その言葉が出てくる時刻へすぐに移動できます。',
        en: 'Search the transcript to jump straight to the moment where a word is spoken.',
        es: 'Busque en la transcripción para ir directamente al momento en que se dice una palabra.',
        fr: 'Recherchez dans la transcription pour aller directement au moment où un mot est prononcé.',
        ar: 'ابحث في النص المكتوب للانتقال مباشرة إلى اللحظة التي تُقال فيها الكلمة.',
        hi: 'किसी शब्द के बोले जाने के क्षण पर सीधे जाने के लिए ट्रांसक्रिप्ट में खोजें।',
      },
    },
  ],
}
