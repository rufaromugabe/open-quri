#!/usr/bin/env python3
"""Generate synthetic, localized demo slide PDFs for the lecture-recording mock.

Writes slides-{locale}.pdf (ja, en, es, fr, ar, hi) into the output directory.
Uses PyMuPDF's HTML box layout so Arabic is shaped and laid out right-to-left.
No course data and no API keys are used.
"""
import glob
import os
import sys

import pymupdf

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "public", "demo-recording"
)

FONT_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts")]


def find_font(patterns, fallback):
    for pattern in patterns:
        for base in FONT_DIRS:
            hits = sorted(glob.glob(os.path.join(base, "**", pattern), recursive=True))
            if hits:
                return hits[0]
    return fallback


LATIN = find_font(["LiberationSans-Regular.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf"], None)
LATIN_BOLD = find_font(["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf"], LATIN)
# Prefer TrueType Japanese fonts: PyMuPDF cannot subset the CFF outlines in Noto CJK .ttc files.
CJK = find_font(["NotoSansJP-Regular.ttf", "BIZUDPGothic-Regular.ttf", "BIZUDPMincho-Regular.ttf", "NotoSansCJK-Regular.ttc"], LATIN)
CJK_BOLD = find_font(["NotoSansJP-Bold.ttf", "BIZUDPGothic-Bold.ttf", "BIZUDPMincho-Bold.ttf", "NotoSansCJK-Bold.ttc"], CJK)
ARABIC = find_font(["NotoSansArabic-VariableFont_wdth,wght.ttf", "NotoSansArabic*.ttf", "NotoNaskhArabic*.ttf", "Kufam*.ttf"], LATIN)
DEVANAGARI = find_font(["NotoSansDevanagari-VariableFont_wdth,wght.ttf", "NotoSansDevanagari*.ttf"], LATIN)

SLIDES = {
    "en": dict(font=LATIN, bold=LATIN_BOLD, rtl=False, label="English (translated slides)", pages=[
        ("Retrieval-Augmented Generation (RAG)", ["Grounding LLM answers in external documents", "Retrieve, then generate", "Lecture 1 demo recording"]),
        ("Chunking granularity", ["Too coarse: retrieval adds noise", "Too fine: crucial context is lost", "Hybrid search: keywords + dense vectors"]),
        ("Consistent terminology", ["Pass a slide-derived glossary in the prompt", "Keep technical terms stable across languages", "Segments of 15 seconds or less"]),
        ("Evaluation metrics", ["Term accuracy", "Meaning preservation", "Slide-alignment accuracy"]),
    ]),
    "ja": dict(font=CJK, bold=CJK_BOLD, rtl=False, label="日本語（原文スライド）", pages=[
        ("検索拡張生成（RAG）", ["外部資料に基づいてLLMの回答を根拠づける", "検索してから生成する", "第1回 デモ録画"]),
        ("チャンク分割の粒度", ["粗すぎると検索ノイズが増える", "細かすぎると重要な文脈が失われる", "ハイブリッド検索：キーワード＋ベクトル"]),
        ("用語の一貫性", ["スライド由来の用語集をプロンプトに渡す", "言語間で専門用語を安定させる", "15秒以下のセグメント"]),
        ("評価指標", ["用語の正確さ", "意味の保持", "スライド同期の正確さ"]),
    ]),
    "es": dict(font=LATIN, bold=LATIN_BOLD, rtl=False, label="Español (diapositivas traducidas)", pages=[
        ("Generación aumentada por recuperación (RAG)", ["Fundamentar las respuestas del LLM en documentos externos", "Primero recuperar, luego generar", "Clase 1: grabación de demostración"]),
        ("Granularidad de los fragmentos", ["Demasiado grandes: la recuperación añade ruido", "Demasiado pequeños: se pierde contexto crucial", "Búsqueda híbrida: palabras clave + vectores densos"]),
        ("Terminología coherente", ["Incluir en el prompt un glosario extraído de las diapositivas", "Mantener estables los términos técnicos entre idiomas", "Segmentos de 15 segundos o menos"]),
        ("Métricas de evaluación", ["Precisión terminológica", "Conservación del significado", "Precisión de sincronización con las diapositivas"]),
    ]),
    "fr": dict(font=LATIN, bold=LATIN_BOLD, rtl=False, label="Français (diapositives traduites)", pages=[
        ("Génération augmentée par récupération (RAG)", ["Ancrer les réponses du LLM dans des documents externes", "Récupérer, puis générer", "Cours 1 : enregistrement de démonstration"]),
        ("Granularité du découpage", ["Trop grossier : la recherche ajoute du bruit", "Trop fin : un contexte crucial est perdu", "Recherche hybride : mots-clés + vecteurs denses"]),
        ("Terminologie cohérente", ["Fournir dans le prompt un glossaire tiré des diapositives", "Garder les termes techniques stables d'une langue à l'autre", "Segments de 15 secondes ou moins"]),
        ("Métriques d'évaluation", ["Exactitude des termes", "Préservation du sens", "Précision de la synchronisation avec les diapositives"]),
    ]),
    "ar": dict(font=ARABIC, bold=ARABIC, rtl=True, label="العربية (شرائح مترجمة)", pages=[
        ("التوليد المعزز بالاسترجاع (RAG)", ["تأصيل إجابات النماذج اللغوية في وثائق خارجية", "الاسترجاع ثم التوليد", "المحاضرة 1: تسجيل تجريبي"]),
        ("حجم تقسيم المقاطع", ["المقاطع الكبيرة جداً تزيد الضجيج في الاسترجاع", "المقاطع الصغيرة جداً تفقد السياق المهم", "البحث الهجين: كلمات مفتاحية + متجهات كثيفة"]),
        ("اتساق المصطلحات", ["تمرير مسرد مصطلحات مستخرج من الشرائح في الموجه", "الحفاظ على استقرار المصطلحات التقنية عبر اللغات", "مقاطع مدتها 15 ثانية أو أقل"]),
        ("مقاييس التقييم", ["دقة المصطلحات", "الحفاظ على المعنى", "دقة المزامنة مع الشرائح"]),
    ]),
    "hi": dict(font=DEVANAGARI, bold=DEVANAGARI, rtl=False, label="हिन्दी (अनूदित स्लाइड्स)", pages=[
        ("रिट्रीवल-ऑगमेंटेड जनरेशन (RAG)", ["बाहरी दस्तावेज़ों के आधार पर LLM के उत्तरों को प्रमाणित करना", "पहले खोजें, फिर जनरेट करें", "व्याख्यान 1: डेमो रिकॉर्डिंग"]),
        ("खंड विभाजन की बारीकी", ["बहुत बड़े खंड: खोज में शोर बढ़ता है", "बहुत छोटे खंड: महत्वपूर्ण संदर्भ खो जाता है", "हाइब्रिड खोज: कीवर्ड + डेंस वेक्टर"]),
        ("शब्दावली की एकरूपता", ["प्रॉम्प्ट में स्लाइड से बनी शब्दावली देना", "भाषाओं के बीच तकनीकी शब्दों को स्थिर रखना", "15 सेकंड या उससे छोटे खंड"]),
        ("मूल्यांकन मानदंड", ["शब्दावली की सटीकता", "अर्थ का संरक्षण", "स्लाइड सिंक की सटीकता"]),
    ]),
}

W, H = 960, 540


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build(locale, spec):
    doc = pymupdf.open()
    rtl = spec["rtl"]
    direction = "rtl" if rtl else "ltr"
    align = "right" if rtl else "left"
    archive = pymupdf.Archive()
    css = ["body { margin: 0; }"]
    if spec["font"]:
        archive.add(spec["font"], "regular.font")
        css.append("@font-face { font-family: slide; src: url(regular.font); }")
    if spec["bold"]:
        archive.add(spec["bold"], "bold.font")
        css.append("@font-face { font-family: slidebold; src: url(bold.font); font-weight: bold; }")
    css = "\n".join(css)
    family = "slide, sans-serif"
    bold_family = "slidebold, slide, sans-serif"
    for i, (title, bullets) in enumerate(spec["pages"], 1):
        page = doc.new_page(width=W, height=H)
        page.draw_rect(pymupdf.Rect(0, 0, W, H), color=None, fill=(0.97, 0.97, 0.99))
        page.draw_rect(pymupdf.Rect(0, 0, W, 14), color=None, fill=(0.15, 0.25, 0.55))
        # Explicit bullet glyphs keep the marker on the correct side for RTL lists.
        items = "".join(
            (
                f'<div style="margin-bottom:14px">{esc(b)}<span style="padding-left:14px">•</span></div>'
                if rtl
                else f'<div style="margin-bottom:14px"><span style="padding-right:14px">•</span>{esc(b)}</div>'
            )
            for b in bullets
        )
        html = f"""
        <div dir="{direction}" style="font-family:{family}; text-align:{align}; color:#1a1a26;">
          <div style="font-family:{bold_family}; font-weight:bold; font-size:38px; margin-bottom:26px;">{esc(title)}</div>
          <div style="font-size:25px;">{items}</div>
        </div>"""
        page.insert_htmlbox(pymupdf.Rect(64, 70, W - 64, H - 80), html, css=css, archive=archive)
        label_html = f'<span style="font-family:{family}; font-size:16px; color:#666680;">{esc(spec["label"])}</span>'
        num_html = f'<span style="font-family:{family}; font-size:16px; color:#666680;">{i} / {len(spec["pages"])}</span>'
        mid = W / 2
        left_rect, right_rect = pymupdf.Rect(64, H - 64, mid, H - 24), pymupdf.Rect(mid, H - 64, W - 64, H - 24)
        # RTL decks put the label on the right and the page number on the left.
        boxes = (
            [(num_html, left_rect, "left", "ltr"), (label_html, right_rect, "left", "rtl")]
            if rtl
            else [(label_html, left_rect, "left", "ltr"), (num_html, right_rect, "right", "ltr")]
        )
        for content, rect, text_align, box_dir in boxes:
            page.insert_htmlbox(
                rect,
                f'<div dir="{box_dir}" style="text-align:{text_align};">{content}</div>',
                css=css,
                archive=archive,
            )
    os.makedirs(OUT, exist_ok=True)
    target = os.path.join(OUT, f"slides-{locale}.pdf")
    doc.subset_fonts()
    doc.save(target, garbage=3, deflate=True)
    print("Generated", target)


if __name__ == "__main__":
    for locale, spec in SLIDES.items():
        build(locale, spec)
