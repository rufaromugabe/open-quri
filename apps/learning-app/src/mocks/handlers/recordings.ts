import { UTOKYO_COURSE } from '../data/utokyo-ocw'
import { seededDemoRecording } from '../data/seeded-demo-recording'
import { http, HttpResponse } from 'msw'
import type { components } from '@quri/contracts/types'

type LectureRecording = components['schemas']['LectureRecording']

/** 全 6 言語（ja/en/es/fr/ar/hi）の対訳文字起こしとスライド同期を持つ合成デモ講義を返す。 */
export function buildDemoRecording(courseSlug: string, lectureSlug: string): LectureRecording {
  const materialId = `${courseSlug}-${lectureSlug}-mat-1`
  return {
    sourceLocale: 'ja',
    availableLocales: ['ja', 'en', 'es', 'fr', 'ar', 'hi'],
    duration: 96,
    media: {
      ja: {
        videoUrl: '/demo-recording/original-ja.mp4',
        audioLabel: '日本語（オリジナル）',
        machineTranslated: false,
      },
      en: {
        videoUrl: '/demo-recording/dubbed-en.mp4',
        audioLabel: 'English (Dubbed)',
        machineTranslated: true,
      },
      es: {
        videoUrl: '/demo-recording/dubbed-es.mp4',
        audioLabel: 'Español (Doblaje)',
        machineTranslated: true,
      },
      fr: {
        videoUrl: '/demo-recording/dubbed-fr.mp4',
        audioLabel: 'Français (Doublé)',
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
      materialId,
      // 言語ごとの合成デモスライド（scripts/generate-demo-recording.mjs で生成、git 管理外）。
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
      { start: 0, end: 24, page: 1 },
      { start: 24, end: 48, page: 2 },
      { start: 48, end: 72, page: 3 },
      { start: 72, end: 96, page: 4 },
    ],
    lines: [
      {
        idx: 0,
        start: 0,
        end: 12,
        speaker: 'Dr. Sato',
        slidePage: 1,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: '皆さんこんにちは。今日は検索拡張生成（RAG）の設計と多言語での評価について解説します。',
          en: 'Hello everyone. Today we will examine how to design Retrieval-Augmented Generation and evaluate it across languages.',
          es: 'Hola a todos. Hoy analizaremos cómo diseñar la generación aumentada por recuperación y evaluarla en varios idiomas.',
          fr: 'Bonjour à tous. Aujourd’hui, nous allons voir comment concevoir la génération augmentée par récupération et l’évaluer dans plusieurs langues.',
          ar: 'مرحباً بالجميع. سنتناول اليوم كيفية تصميم التوليد المعزز بالاسترجاع وتقييمه عبر عدة لغات.',
          hi: 'नमस्ते सभी को। आज हम रिट्रीवल-ऑगमेंटेड जनरेशन को डिज़ाइन करने और कई भाषाओं में उसका मूल्यांकन करने का तरीका समझेंगे।',
        },
      },
      {
        idx: 1,
        start: 12,
        end: 24,
        speaker: 'Dr. Sato',
        slidePage: 1,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: '大規模言語モデルは最新の専門知識を記憶していないため、外部の資料を検索して根拠を補います。',
          en: 'Because large language models do not memorize up-to-date domain documents, we retrieve external sources to ground their answers.',
          es: 'Como los modelos grandes de lenguaje no memorizan documentos recientes, recuperamos fuentes externas para fundamentar sus respuestas.',
          fr: 'Comme les grands modèles de langage ne mémorisent pas les documents récents, nous récupérons des sources externes pour fonder leurs réponses.',
          ar: 'لأن النماذج اللغوية الكبيرة لا تحفظ الوثائق الحديثة، نقوم باسترجاع مصادر خارجية لتأصيل إجاباتها.',
          hi: 'चूँकि बड़े भाषा मॉडल नवीनतम दस्तावेज़ याद नहीं रखते, इसलिए हम उनके उत्तरों को प्रमाणित करने के लिए बाहरी स्रोत खोजते हैं।',
        },
      },
      {
        idx: 2,
        start: 24,
        end: 36,
        speaker: 'Dr. Sato',
        slidePage: 2,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: 'スライド2をご覧ください。チャンク分割の粒度が粗すぎるとノイズが増え、細かすぎると文脈が失われます。',
          en: 'Look at slide 2. If chunks are too coarse, retrieval adds noise; if they are too fine, crucial context is lost.',
          es: 'Miren la diapositiva 2. Si los fragmentos son demasiado grandes, aumenta el ruido; si son demasiado pequeños, se pierde el contexto clave.',
          fr: 'Regardez la diapositive 2. Si les segments sont trop longs, le bruit augmente ; s’ils sont trop courts, le contexte essentiel se perd.',
          ar: 'انظروا إلى الشريحة 2. إذا كانت المقاطع كبيرة جداً يزداد الضجيج، وإذا كانت صغيرة جداً يُفقد السياق المهم.',
          hi: 'स्लाइड 2 देखें। यदि चंक्स बहुत बड़े हों तो शोर बढ़ता है, और बहुत छोटे हों तो महत्वपूर्ण संदर्भ खो जाता है।',
        },
      },
      {
        idx: 3,
        start: 36,
        end: 48,
        speaker: 'Dr. Sato',
        slidePage: 2,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: 'そこで、キーワード検索とベクトル検索を組み合わせるハイブリッド検索が実務ではよく使われます。',
          en: 'In practice, hybrid search combining keyword matching with dense vector retrieval balances exact terms and semantic meaning.',
          es: 'En la práctica, la búsqueda híbrida que combina palabras clave y vectores densos equilibra términos exactos y significado semántico.',
          fr: 'En pratique, la recherche hybride combinant mots-clés et vecteurs denses équilibre termes exacts et sens sémantique.',
          ar: 'عملياً، يوازن البحث الهجين بين مطابقة الكلمات المفتاحية والاسترجاع المتجهي الدلالي للحفاظ على المصطلحات الدقيقة والمعنى.',
          hi: 'व्यावहारिक रूप से, कीवर्ड मिलान और वेक्टर खोज को जोड़ने वाली हाइब्रिड खोज सटीक शब्दों और अर्थ के बीच संतुलन बनाती है।',
        },
      },
      {
        idx: 4,
        start: 48,
        end: 60,
        speaker: 'Dr. Sato',
        slidePage: 3,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: '次のスライド3では、専門用語集をプロンプトに渡すことで翻訳の一貫性を保つ手法を示しています。',
          en: 'Next, slide 3 illustrates how passing a slide-derived glossary keeps technical terminology consistent during translation.',
          es: 'A continuación, la diapositiva 3 muestra cómo un glosario extraído de las diapositivas mantiene coherente la terminología técnica al traducir.',
          fr: 'Ensuite, la diapositive 3 montre comment un glossaire issu des diapositives maintient la cohérence des termes techniques lors de la traduction.',
          ar: 'بعد ذلك، توضح الشريحة 3 كيف يحافظ تمرير مسرد مصطلحات مستخرج من الشرائح على اتساق المصطلحات التقنية أثناء الترجمة.',
          hi: 'अगली स्लाइड 3 दर्शाती है कि स्लाइड से बनी शब्दावली देने से अनुवाद के दौरान तकनीकी शब्दों की एकरूपता बनी रहती है।',
        },
      },
      {
        idx: 5,
        start: 60,
        end: 72,
        speaker: 'Dr. Sato',
        slidePage: 3,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: '長い発話を15秒以内に区切ることで、字幕とスライドの切り替えが自然に揃います。',
          en: 'Splitting long utterances to 15 seconds or less keeps captions, dubbed speech, and slide transitions tightly aligned.',
          es: 'Dividir las intervenciones largas en bloques de 15 segundos o menos mantiene alineados subtítulos, doblaje y cambios de diapositiva.',
          fr: 'Découper les passages longs en segments de 15 secondes maximum garde les sous-titres, le doublage et les diapositives bien synchronisés.',
          ar: 'تقسيم المقاطع الطويلة إلى 15 ثانية أو أقل يحافظ على تزامن الترجمة المصاحبة والدبلجة وانتقالات الشرائح بدقة.',
          hi: 'लंबे वाक्यों को 15 सेकंड या उससे कम में बाँटने से कैप्शन, डब आवाज़ और स्लाइड बदलाव सटीक रूप से मेल खाते हैं।',
        },
      },
      {
        idx: 6,
        start: 72,
        end: 84,
        speaker: 'Dr. Sato',
        slidePage: 4,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: '最後にスライド4の評価指標です。用語正確率、意味保持率、スライド同期率の3点で品質を測ります。',
          en: 'Finally, slide 4 summarizes our evaluation metrics: term accuracy, meaning preservation, and slide-alignment accuracy.',
          es: 'Por último, la diapositiva 4 resume nuestras métricas: precisión terminológica, fidelidad de significado y sincronización de diapositivas.',
          fr: 'Enfin, la diapositive 4 résume nos métriques : précision terminologique, préservation du sens et alignement des diapositives.',
          ar: 'أخيراً، تلخص الشريحة 4 مقاييس التقييم: دقة المصطلحات، الحفاظ على المعنى، ودقة مزامنة الشرائح.',
          hi: 'अंत में, स्लाइड 4 हमारे मूल्यांकन मानकों का सारांश देती है: शब्दावली की सटीकता, अर्थ का संरक्षण और स्लाइड सिंक सटीकता।',
        },
      },
      {
        idx: 7,
        start: 84,
        end: 96,
        speaker: 'Dr. Sato',
        slidePage: 4,
        machineTranslatedLocales: ['en', 'es', 'fr', 'ar', 'hi'],
        text: {
          ja: 'ぜひ画面上で言語を切り替え、原文と並べて確認しながら理解を深めてください。',
          en: 'Try switching languages right here and comparing with the original slides to deepen your understanding.',
          es: 'Prueba a cambiar de idioma aquí mismo y comparar con las diapositivas originales para profundizar tu comprensión.',
          fr: 'Essayez de changer de langue ici même et de comparer avec les diapositives originales pour approfondir votre compréhension.',
          ar: 'جرّب التبديل بين اللغات هنا ومقارنتها مع الشرائح الأصلية لتعميق فهمك.',
          hi: 'अपनी समझ को और गहरा करने के लिए यहीं भाषा बदलें और मूल स्लाइड्स के साथ तुलना करके देखें।',
        },
      },
    ],
  }
}

export const recordingsHandlers = [
  http.get('/v1/courses/:courseSlug/lectures/:lectureSlug/recording', ({ params }) => {
    const courseSlug = String(params.courseSlug ?? '')
    const lectureSlug = String(params.lectureSlug ?? '')
    if (!courseSlug || !lectureSlug) {
      return HttpResponse.json({ detail: 'Recording not found' }, { status: 404 })
    }
    if (courseSlug === UTOKYO_COURSE) {
      return HttpResponse.json({ detail: 'Recording not found' }, { status: 404 })
    }
    if (courseSlug === 'openquri-demo' && lectureSlug === 'demo-lecture') {
      return HttpResponse.json(seededDemoRecording)
    }
    return HttpResponse.json(buildDemoRecording(courseSlug, lectureSlug))
  }),
]
