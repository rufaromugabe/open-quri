#!/usr/bin/env python3
"""Regenerate the Apache-2.0 seeded demo recording for OpenQuri.

Everything here is original and synthetic: slide text written for this demo,
speech from edge-tts (Microsoft neural voices, used only to synthesize these
short lines), and a drawn speaker placeholder. No course data is used.

Output: seed/demo-recording/  (committed), copied into place by `pnpm seed`.

Needs: ffmpeg, edge-tts (pip install edge-tts), PyMuPDF, Pillow, network for TTS.
Run from the repo root:  python3 scripts/generate-seed-demo.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "seed" / "demo-recording"
W, H = 1280, 720
FPS = 10
SEG = 10.0  # seconds per transcript line

# Speaker camera sits in the bottom-left corner, on top of the slide area,
# so the player redraws it as a picture-in-picture over the translated slide.
SLIDE_REGION = {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
SPEAKER_BOX = {"x": 0.015, "y": 0.66, "width": 0.2, "height": 0.31, "position": "bottom-left"}

VOICES = {
    "ja": "ja-JP-NanamiNeural",
    "en": "en-US-GuyNeural",
    "es": "es-ES-AlvaroNeural",
    "fr": "fr-FR-YvesNeural",
    "ar": "ar-SA-HamedNeural",
    "hi": "hi-IN-SwaraNeural",
}

LINES = [
    {
        "ja": "みなさん、こんにちは。今日は、講義の録画を自分の言語で見る方法を紹介します。",
        "en": "Hello everyone. Today I will show how you can watch a lecture recording in your own language.",
        "es": "Hola a todos. Hoy les mostraré cómo ver la grabación de una clase en su propio idioma.",
        "fr": "Bonjour à tous. Aujourd'hui, je vais montrer comment regarder l'enregistrement d'un cours dans votre langue.",
        "ar": "مرحباً بالجميع. سأعرض اليوم كيف يمكنكم مشاهدة تسجيل المحاضرة بلغتكم.",
        "hi": "सभी को नमस्कार। आज मैं दिखाऊँगा कि व्याख्यान की रिकॉर्डिंग को अपनी भाषा में कैसे देखें।",
    },
    {
        "ja": "コースの教材には、講義録画へのリンクが載っています。そのリンクから録画を読み込みます。",
        "en": "The course materials include a link to the lecture recording. We load the recording from that link.",
        "es": "Los materiales del curso incluyen un enlace a la grabación de la clase. Cargamos la grabación desde ese enlace.",
        "fr": "Les supports du cours contiennent un lien vers l'enregistrement. Nous chargeons l'enregistrement à partir de ce lien.",
        "ar": "تتضمن مواد المقرر رابطاً إلى تسجيل المحاضرة. نحمّل التسجيل من ذلك الرابط.",
        "hi": "कोर्स सामग्री में व्याख्यान रिकॉर्डिंग का लिंक होता है। हम उसी लिंक से रिकॉर्डिंग लेते हैं।",
    },
    {
        "ja": "表示言語を切り替えると、音声、字幕、スライドがまとめて切り替わります。",
        "en": "When you switch the display language, the audio, captions, and slides change together.",
        "es": "Al cambiar el idioma de visualización, el audio, los subtítulos y las diapositivas cambian a la vez.",
        "fr": "Quand vous changez la langue d'affichage, l'audio, les sous-titres et les diapositives changent ensemble.",
        "ar": "عند تغيير لغة العرض، يتغير الصوت والترجمة النصية والشرائح معاً.",
        "hi": "जब आप प्रदर्शन भाषा बदलते हैं, तो ऑडियो, कैप्शन और स्लाइड एक साथ बदल जाते हैं।",
    },
    {
        "ja": "文字起こしを検索すると、その言葉が出てくる時刻へすぐに移動できます。",
        "en": "Search the transcript to jump straight to the moment where a word is spoken.",
        "es": "Busque en la transcripción para ir directamente al momento en que se dice una palabra.",
        "fr": "Recherchez dans la transcription pour aller directement au moment où un mot est prononcé.",
        "ar": "ابحث في النص المكتوب للانتقال مباشرة إلى اللحظة التي تُقال فيها الكلمة.",
        "hi": "किसी शब्द के बोले जाने के क्षण पर सीधे जाने के लिए ट्रांसक्रिप्ट में खोजें।",
    },
]

SLIDES = {
    "ja": ("日本語（原文スライド）", [
        ("自分の言語で講義を見る", ["講義録画の多言語デモ", "OpenQuri デモコース"]),
        ("教材に載っている録画リンク", ["コース教材のリンクから録画を読み込む", "録画を Quri の中で索引づけして吹き替える"]),
        ("表示言語を切り替える", ["音声・字幕・スライドが一緒に切り替わる", "日本語・英語・スペイン語ほか"]),
        ("文字起こしを検索する", ["言葉を検索して、その時刻へ移動", "原文の日本語と並べて確認"]),
    ]),
    "en": ("English (translated slides)", [
        ("Watch lectures in your language", ["Multilingual lecture recording demo", "OpenQuri demo course"]),
        ("The recording link in the materials", ["Load the recording from the course material link", "Index and dub it inside Quri"]),
        ("Switch the display language", ["Audio, captions, and slides change together", "Japanese, English, Spanish, and more"]),
        ("Search the transcript", ["Find a word and jump to that moment", "Compare with the original Japanese"]),
    ]),
    "es": ("Español (diapositivas traducidas)", [
        ("Vea las clases en su idioma", ["Demostración multilingüe de grabaciones", "Curso de demostración de OpenQuri"]),
        ("El enlace de la grabación en los materiales", ["Cargar la grabación desde el enlace del material", "Indexarla y doblarla dentro de Quri"]),
        ("Cambie el idioma de visualización", ["Audio, subtítulos y diapositivas cambian a la vez", "Japonés, inglés, español y más"]),
        ("Busque en la transcripción", ["Encuentre una palabra y vaya a ese momento", "Compare con el japonés original"]),
    ]),
    "fr": ("Français (diapositives traduites)", [
        ("Regardez les cours dans votre langue", ["Démonstration multilingue d'enregistrements", "Cours de démonstration OpenQuri"]),
        ("Le lien de l'enregistrement dans les supports", ["Charger l'enregistrement depuis le lien du support", "L'indexer et le doubler dans Quri"]),
        ("Changez la langue d'affichage", ["Audio, sous-titres et diapositives changent ensemble", "Japonais, anglais, espagnol et plus"]),
        ("Recherchez dans la transcription", ["Trouvez un mot et allez à ce moment", "Comparez avec le japonais original"]),
    ]),
    "ar": ("العربية (شرائح مترجمة)", [
        ("شاهد المحاضرات بلغتك", ["عرض توضيحي متعدد اللغات لتسجيلات المحاضرات", "مقرر OpenQuri التجريبي"]),
        ("رابط التسجيل في المواد", ["تحميل التسجيل من رابط مواد المقرر", "فهرسته ودبلجته داخل Quri"]),
        ("غيّر لغة العرض", ["يتغير الصوت والترجمة النصية والشرائح معاً", "اليابانية والإنجليزية والإسبانية وغيرها"]),
        ("ابحث في النص المكتوب", ["ابحث عن كلمة وانتقل إلى تلك اللحظة", "قارن مع النص الياباني الأصلي"]),
    ]),
    "hi": ("हिन्दी (अनूदित स्लाइड्स)", [
        ("व्याख्यान अपनी भाषा में देखें", ["व्याख्यान रिकॉर्डिंग का बहुभाषी डेमो", "OpenQuri डेमो कोर्स"]),
        ("सामग्री में रिकॉर्डिंग का लिंक", ["कोर्स सामग्री के लिंक से रिकॉर्डिंग लें", "उसे Quri के अंदर इंडेक्स और डब करें"]),
        ("प्रदर्शन भाषा बदलें", ["ऑडियो, कैप्शन और स्लाइड एक साथ बदलते हैं", "जापानी, अंग्रेज़ी, स्पेनिश आदि"]),
        ("ट्रांसक्रिप्ट में खोजें", ["शब्द खोजें और उस क्षण पर जाएँ", "मूल जापानी के साथ तुलना करें"]),
    ]),
}

FONT_CANDIDATES = {
    "ja": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"],
    "ar": ["/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"],
    "hi": ["/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"],
}
LATIN = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"


def font_for(locale: str) -> str | None:
    import glob
    for pat in FONT_CANDIDATES.get(locale, [LATIN]):
        hits = sorted(glob.glob(pat.replace("Regular.ttf", "*.ttf"))) or sorted(glob.glob(pat))
        if hits:
            return hits[0]
    return LATIN if Path(LATIN).exists() else None


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_slide(locale: str, index: int, scale: float = 1.0) -> bytes:
    label, pages = SLIDES[locale]
    title, bullets = pages[index]
    rtl = locale == "ar"
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    page.draw_rect(pymupdf.Rect(0, 0, W, H), color=None, fill=(0.98, 0.98, 0.985))
    page.draw_rect(pymupdf.Rect(0, 0, W, 16), color=None, fill=(0.12, 0.32, 0.62))
    archive = pymupdf.Archive()
    css = "body{margin:0}"
    f = font_for(locale)
    if f:
        archive.add(f, "f.font")
        css += "@font-face{font-family:s;src:url(f.font)}"
    align = "right" if rtl else "left"
    items = "".join(
        f'<div style="margin-bottom:18px">{esc(b)}{" •" if rtl else ""}</div>' if rtl
        else f'<div style="margin-bottom:18px">• {esc(b)}</div>'
        for b in bullets
    )
    html = (
        f'<div dir="{"rtl" if rtl else "ltr"}" style="font-family:s,sans-serif;text-align:{align};color:#161a22">'
        f'<div style="font-size:58px;font-weight:bold;margin-bottom:36px">{esc(title)}</div>'
        f'<div style="font-size:36px;color:#2c3340">{items}</div></div>'
    )
    page.insert_htmlbox(pymupdf.Rect(90, 110, W - 90, H - 120), html, css=css, archive=archive)
    foot = f'<span style="font-family:s,sans-serif;font-size:22px;color:#5b6472">{esc(label)}</span>'
    num = f'<span style="font-family:s,sans-serif;font-size:22px;color:#5b6472">{index + 1} / {len(pages)}</span>'
    if rtl:
        page.insert_htmlbox(pymupdf.Rect(60, H - 70, 400, H - 30), f'<div style="text-align:left">{num}</div>', css=css, archive=archive)
        page.insert_htmlbox(pymupdf.Rect(W - 600, H - 70, W - 60, H - 30), f'<div style="text-align:right">{foot}</div>', css=css, archive=archive)
    else:
        # keep the label clear of the bottom-left speaker camera in the source video
        page.insert_htmlbox(pymupdf.Rect(W * 0.25, H - 70, W * 0.75, H - 30), f'<div style="text-align:center">{foot}</div>', css=css, archive=archive)
        page.insert_htmlbox(pymupdf.Rect(W - 300, H - 70, W - 60, H - 30), f'<div style="text-align:right">{num}</div>', css=css, archive=archive)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
    return pix.tobytes("png")


def build_pdfs() -> None:
    for locale in SLIDES:
        doc = pymupdf.open()
        for i in range(4):
            png = render_slide(locale, i)
            page = doc.new_page(width=W, height=H)
            page.insert_image(page.rect, stream=png)
        doc.subset_fonts()
        doc.save(OUT / f"slides-{locale}.pdf", garbage=4, deflate=True)
        doc.close()


def speaker_tile(w: int, h: int, mouth: float) -> Image.Image:
    img = Image.new("RGB", (w, h), (38, 44, 56))
    d = ImageDraw.Draw(img)
    cx = w / 2
    # shoulders
    d.ellipse([cx - w * 0.36, h * 0.62, cx + w * 0.36, h * 1.25], fill=(52, 96, 150))
    # head
    d.ellipse([cx - w * 0.17, h * 0.16, cx + w * 0.17, h * 0.66], fill=(222, 190, 160))
    # hair
    d.pieslice([cx - w * 0.18, h * 0.12, cx + w * 0.18, h * 0.5], 180, 360, fill=(40, 32, 30))
    # eyes
    for ex in (-0.065, 0.065):
        d.ellipse([cx + ex * w - 4, h * 0.38 - 4, cx + ex * w + 4, h * 0.38 + 4], fill=(30, 30, 30))
    # mouth opens with the audio level
    mh = 3 + mouth * h * 0.05
    d.ellipse([cx - w * 0.045, h * 0.52 - mh / 2, cx + w * 0.045, h * 0.52 + mh / 2], fill=(120, 50, 50))
    return img


def audio_levels(path: Path, frames: int) -> list[float]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout
    import array
    samples = array.array("h", raw)
    per = 8000 // FPS
    levels = []
    for i in range(frames):
        chunk = samples[i * per:(i + 1) * per]
        if not chunk:
            levels.append(0.0)
            continue
        rms = (sum(s * s for s in chunk) / len(chunk)) ** 0.5
        levels.append(min(1.0, rms / 4000))
    return levels


async def tts(text: str, voice: str, dest: Path) -> None:
    err = b""
    for attempt in range(4):
        proc = await asyncio.create_subprocess_exec(
            "edge-tts", "--voice", voice, "--text", text, "--write-media", str(dest),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, err = await proc.communicate()
        if proc.returncode == 0:
            return
        await asyncio.sleep(2 * (attempt + 1))
    raise RuntimeError(err.decode())


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return float(out.strip())


async def build_track(locale: str, tmp: Path) -> Path:
    parts = []
    for i, line in enumerate(LINES):
        raw = tmp / f"{locale}-{i}.mp3"
        await tts(line[locale], VOICES[locale], raw)
        d = duration(raw)
        if d > SEG - 0.4:
            raise SystemExit(f"{locale} line {i} is {d:.2f}s, longer than the {SEG}s slot")
        wav = tmp / f"{locale}-{i}.wav"
        # pad each line to its slot so every language stays on the same clock
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af",
             f"adelay=250,apad=whole_dur={SEG}", "-t", str(SEG), "-ar", "24000", "-ac", "1", str(wav)],
            check=True,
        )
        parts.append(wav)
    lst = tmp / f"{locale}.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    full = tmp / f"{locale}.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(full)], check=True)
    return full


def build_video_frames(tmp: Path, ja_audio: Path) -> Path:
    frames_dir = tmp / "frames"
    frames_dir.mkdir()
    total = int(SEG * len(LINES) * FPS)
    levels = audio_levels(ja_audio, total)
    slides = []
    for i in range(len(LINES)):
        p = tmp / f"slide-{i}.png"
        p.write_bytes(render_slide("ja", i))
        slides.append(Image.open(p).convert("RGB").resize((W, H)))
    bw, bh = int(SPEAKER_BOX["width"] * W), int(SPEAKER_BOX["height"] * H)
    bx, by = int(SPEAKER_BOX["x"] * W), int(SPEAKER_BOX["y"] * H)
    for n in range(total):
        frame = slides[min(len(LINES) - 1, int(n // (SEG * FPS)))].copy()
        tile = speaker_tile(bw, bh, levels[n])
        frame.paste(tile, (bx, by))
        ImageDraw.Draw(frame).rectangle([bx, by, bx + bw - 1, by + bh - 1], outline=(210, 214, 220), width=2)
        frame.save(frames_dir / f"f{n:04d}.png")
    return frames_dir


def mux(frames_dir: Path, audio: Path, dest: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(frames_dir / "f%04d.png"),
         "-i", str(audio), "-c:v", "libx264", "-preset", "slow", "-crf", "30", "-tune", "stillimage",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-ac", "1", "-ar", "24000",
         "-movflags", "+faststart", "-shortest", str(dest)],
        check=True,
    )


def write_recording_json() -> None:
    media = {}
    for locale in SLIDES:
        name = f"original-ja.mp4" if locale == "ja" else f"dubbed-{locale}.mp4"
        media[locale] = {
            "videoUrl": name,
            "audioLabel": {
                "ja": "日本語（オリジナル）", "en": "English (dubbed)", "es": "Español (doblado)",
                "fr": "Français (doublé)", "ar": "العربية (مدبلج)", "hi": "हिन्दी (डब किया गया)",
            }[locale],
            "machineTranslated": locale != "ja",
        }
    lines = []
    for i, line in enumerate(LINES):
        lines.append({
            "idx": i,
            "start": round(i * SEG, 3),
            "end": round((i + 1) * SEG, 3),
            "speaker": "Instructor",
            "slidePage": i + 1,
            "machineTranslatedLocales": [l for l in SLIDES if l != "ja"],
            "text": dict(line),
        })
    rec = {
        "sourceLocale": "ja",
        "availableLocales": list(SLIDES),
        "duration": SEG * len(LINES),
        "media": media,
        "slides": {
            "materialId": "openquri-demo-demo-lecture-mat-1",
            "documents": {l: f"slides-{l}.pdf" for l in SLIDES},
        },
        "slideTimeline": [
            {"start": i * SEG, "end": (i + 1) * SEG, "page": i + 1} for i in range(len(LINES))
        ],
        "slideRegion": SLIDE_REGION,
        "speakerBox": SPEAKER_BOX,
        "lines": lines,
    }
    (OUT / "recording.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


async def main() -> None:
    for tool in ("ffmpeg", "ffprobe", "edge-tts"):
        if not shutil.which(tool):
            raise SystemExit(f"missing {tool}")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        tracks = {}
        for locale in SLIDES:
            tracks[locale] = await build_track(locale, tmp)
            print("voice", locale)
        frames = build_video_frames(tmp, tracks["ja"])
        for locale, audio in tracks.items():
            dest = OUT / ("original-ja.mp4" if locale == "ja" else f"dubbed-{locale}.mp4")
            mux(frames, audio, dest)
            print("video", dest.name, dest.stat().st_size)
    build_pdfs()
    write_recording_json()
    total = sum(p.stat().st_size for p in OUT.iterdir())
    print("total bytes", total)


if __name__ == "__main__":
    asyncio.run(main())
