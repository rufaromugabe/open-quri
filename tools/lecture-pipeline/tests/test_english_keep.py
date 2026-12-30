"""English speech stays in the speaker's original voice. All sentences here are invented."""

from __future__ import annotations

import numpy as np

from quri_lecture_pipeline.english_keep import (
    ENGLISH,
    FRAGMENT,
    OTHER,
    classify_line,
    describe_stretches,
    find_kept_lines,
    letters_only,
    mark_kept_lines,
    restore_spacing,
)
from quri_lecture_pipeline.original_audio import SR, insert_original, plan_spans


def line(idx, start, end, text, speaker="Speaker 2"):
    return {"idx": idx, "start": start, "end": end, "speaker": speaker, "text": {"ja": text}}


def test_english_without_spaces_and_fillers_is_english():
    assert classify_line("fortheglobalstudentsあのhelloagainmynameisSam") == ENGLISH
    assert classify_line("そうはいあのhellowelcomeeveryoneあの") == ENGLISH
    assert classify_line("ifyouareattendingthelivetalkpleaseusethecaptions") == ENGLISH


def test_japanese_with_english_terms_is_not_english():
    assert classify_line("今日はAIエンジニアリングとGitHubの使い方を説明します") == OTHER
    assert classify_line("このuvpytest") == FRAGMENT
    assert classify_line("えっとMCPA2Aみたいな") != ENGLISH
    quoted = "例えばここに書いてあるIhavebeenwaitingforthiscourseっていう文を分析します"
    assert classify_line(quoted) == OTHER


def test_latin_source_does_not_take_other_languages_for_english():
    assert classify_line("Hola a todos, bienvenidos a la clase de hoy.", "es") == OTHER
    assert classify_line("Bonjour à tous et bienvenue dans ce cours.", "fr") == OTHER
    assert classify_line("Guten Tag zusammen, heute sprechen wir über Daten.", "de") == OTHER
    assert classify_line("Hello everyone, welcome to today's class.", "es") == ENGLISH


def test_fragments_follow_english_stretch_of_same_speaker():
    lines = [
        line(0, 0, 6, "それでは始めますのでよろしくお願いします", "Speaker 1"),
        line(1, 7, 10, "hellowelcomeeveryone"),
        line(2, 10.5, 18, "todaywewilltalkaboutthescheduleandthehomework"),
        line(3, 18.2, 18.5, "が"),
        line(4, 19, 20, "andthen"),
        line(5, 20.5, 28, "pleasecheckthewebsiteforyourassignment"),
        line(6, 30, 31, "はい"),
        line(7, 32, 40, "それでは日本語で説明を続けます"),
    ]
    kept, stretches = find_kept_lines(lines, "ja")
    assert kept == [False, True, True, True, True, True, False, False]
    assert [(s.first, s.last) for s in stretches] == [(1, 5)]
    assert "lines 1-5" in describe_stretches(stretches)


def test_isolated_short_english_is_not_kept():
    lines = [
        line(0, 0, 8, "今日はよろしくお願いします"),
        line(1, 9, 10, "thankyou"),
        line(2, 11, 20, "続きまして次の話題に移ります"),
    ]
    kept, stretches = find_kept_lines(lines, "ja")
    assert not any(kept)
    assert stretches == []


def test_restore_spacing_keeps_letters():
    src = "pleasecheckthewebsiteforyourassignment"
    out = restore_spacing(src)
    assert " " in out
    assert letters_only(out) == letters_only(src)


def test_mark_kept_lines(tmp_path):
    import json

    path = tmp_path / "recording.json"
    path.write_text(json.dumps({"lines": [{"idx": 0}, {"idx": 1}]}), encoding="utf-8")
    mark_kept_lines(path, [1])
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "keepOriginalAudio" not in data["lines"][0]
    assert data["lines"][1]["keepOriginalAudio"] is True


def test_insert_original_replaces_only_the_span():
    n = SR * 30
    t = np.arange(n) / SR
    dub = (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    orig = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    lines = [
        line(0, 0, 5, "今日はよろしくお願いします"),
        line(1, 6, 12, "hellowelcomeeveryone"),
        line(2, 12, 20, "todaywewilltalkabouttheschedule"),
        line(3, 22, 28, "それでは日本語に戻ります"),
    ]
    kept, stretches = find_kept_lines(lines, "ja")
    assert kept == [False, True, True, False]
    spans = plan_spans(lines, stretches, None, orig, dub)
    out, report = insert_original(dub, orig, spans)
    assert len(out) == len(dub)
    a = int((spans[0].start + 0.2) * SR)
    b = int((spans[0].end - 0.2) * SR)
    corr = np.corrcoef(out[a:b], orig[a:b])[0, 1]
    assert corr > 0.999
    assert np.array_equal(out[: int(4 * SR)], dub[: int(4 * SR)])
    assert np.array_equal(out[int(24 * SR) :], dub[int(24 * SR) :])
    assert report and report[0]["lines"] == [1, 2]


def test_english_caption_drops_only_fillers_and_japanese():
    from quri_lecture_pipeline.english_keep import english_caption

    source = (
        "お願いします those the pilot lessons あの begin on Monday um uh and i will send "
        "the summary to you 私たち"
    )
    assert english_caption(source) == (
        "Those the pilot lessons begin on Monday and I will send the summary to you."
    )
    assert english_caption("uh, the umbrella is here. um press the button") == (
        "The umbrella is here. Press the button."
    )
    assert english_caption("が") == ""


def test_source_spacing_keeps_japanese_characters():
    source = "あのpleasecheckthewebsiteうん"
    out = restore_spacing(source)
    assert "".join(out.split()) == "".join(source.split())
    assert " " in out
