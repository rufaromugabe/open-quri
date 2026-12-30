"""Citation recovery and line choice, using invented transcript text."""

from src.infrastructure.recording_citations import (
    TranscriptLine,
    answer_says_not_covered,
    choose_line,
    prefer_following_step,
    prefer_named_term,
    recording_starts_in_tool_output,
    refine_line,
)


def _line(idx: int, start: float, ja: str, en: str) -> TranscriptLine:
    return TranscriptLine(idx, start, start + 3, {"ja": ja, "en": en})


def test_search_output_lists_recording_line_starts() -> None:
    text = (
        "[quri:source:S1]\n[Lecture notes]\nHomework is submitted online.\n\n"
        "[quri:source:S2]\n[Sample]\n[Lecture recording transcript: Sample, 4:00-4:20]\n"
        "[4:00] First invented line\n[4:08] Second invented line\n"
    )
    assert recording_starts_in_tool_output(text) == [240.0, 248.0]


def test_not_covered_answers_are_detected() -> None:
    assert answer_says_not_covered("The lecture does not mention tomorrow's forecast.")
    assert answer_says_not_covered("El profesor no hace una mención del pronóstico.")
    assert not answer_says_not_covered("The lecturer explains how to submit the homework.")


def test_question_about_what_comes_after_moves_to_the_next_step() -> None:
    lines = [
        _line(
            0,
            10.0,
            "調べたい課題を見極めるということ。",
            "Identifying the issue you want to study.",
        ),
        _line(
            1,
            14.0,
            "その課題のための材料を集めるということ。",
            "Collecting the material for that issue.",
        ),
        _line(2, 18.0, "集めた材料を整えるということ。", "Preparing the collected material."),
    ]
    question = "What comes after identifying the issue?"
    answer = (
        "After **identifying the issue you want to study**, the next step is "
        "**collecting the material** for that issue."
    )
    chosen = lines[0]
    moved = prefer_following_step(lines, chosen, question=question, answer=answer)
    assert moved is not None
    assert moved.start == 14.0


def test_named_term_prefers_the_line_that_states_it() -> None:
    lines = [
        _line(
            0,
            20.0,
            "データを探索的に見るということ。",
            "Looking through the data in an exploratory way.",
        ),
        _line(
            1,
            28.0,
            "これを探索的データ解析、EDAと呼びます。",
            "This is called exploratory analysis, or EDA.",
        ),
    ]
    question = "探索的データ解析（EDA）とは何ですか？"
    chosen = prefer_named_term(lines, lines[0], question)
    assert chosen is not None
    assert chosen.start == 28.0


def test_first_step_still_uses_the_highlighted_line() -> None:
    lines = [
        _line(0, 30.0, "各段階を行ったり来たりします", "Going back and forth between stages."),
        _line(
            1,
            12.0,
            "調べたい課題を見極めるということ。",
            "Identifying the issue you want to study.",
        ),
    ]
    question = "最初のステップは何ですか？"
    answer = "最初のステップは、**調べたい課題を見極める**ことです。"
    base = choose_line(lines, answer=answer, question=question)
    chosen = refine_line(lines, base, answer=answer, question=question)
    assert chosen is not None
    assert chosen.start == 12.0
