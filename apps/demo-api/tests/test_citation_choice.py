"""Line choice and unsupported recording citations, using invented transcript text."""

from src.infrastructure.recording_citations import (
    TranscriptLine,
    choose_line,
    passage_supports,
    refine_line,
)


def _line(idx: int, start: float, ja: str, en: str) -> TranscriptLine:
    return TranscriptLine(idx, start, start + 4, {"ja": ja, "en": en})


def test_first_step_question_prefers_the_line_that_names_that_step() -> None:
    lines = [
        _line(
            0,
            80.0,
            "この流れはぐるぐる回していく基本のプロセスで、各段階を行ったり来たりします",
            "This cycle is the basic process, going back and forth between stages.",
        ),
        _line(
            1,
            95.0,
            "調べたい課題を見極めるということ。",
            "Identifying the issue you want to study.",
        ),
        _line(
            2,
            99.0,
            "その課題のための材料を集めるということ。",
            "Collecting the material for that issue.",
        ),
    ]
    question = "この流れの最初のステップは何ですか？"
    answer = "最初のステップは、**調べたい課題を見極める**ことです。そのあと材料を集めます。"
    base = choose_line(lines, answer=answer, question=question)
    chosen = refine_line(lines, base, answer=answer, question=question)
    assert chosen is not None
    assert chosen.start == 95.0


def test_named_level_prefers_the_line_that_introduces_that_level() -> None:
    lines = [
        _line(
            0,
            170.0,
            "ある団体が公開している段階の一覧があります",
            "An organization publishes a list of stages.",
        ),
        _line(
            1,
            179.0,
            "はじめの見習い段階の技能は次のようなものです",
            "The beginner apprentice stage skills are as follows.",
        ),
        _line(
            2,
            185.0,
            "まず基礎的な計算の知識を持っている",
            "First, having basic calculation knowledge.",
        ),
    ]
    question = "見習い段階にはどんな技能が必要ですか？"
    answer = "**見習い段階**に必要な技能は、基礎的な計算の知識です。"
    base = choose_line(lines, answer=answer, question=question)
    chosen = refine_line(lines, base, answer=answer, question=question)
    assert chosen is not None
    assert chosen.start == 179.0


def test_named_term_keeps_the_line_that_defines_it() -> None:
    lines = [
        _line(
            0,
            110.0,
            "そのときは図にして分かりやすくします",
            "At that time we use visualization to make it easier.",
        ),
        _line(
            1,
            129.0,
            "この探索と分析を合わせて EDA と呼ぶことがあります",
            "This exploration and analysis is often called EDA.",
        ),
    ]
    question = "Where is exploratory data analysis (EDA) explained?"
    answer = "EDA is explained with **visualization** as part of exploration."
    base = choose_line(lines, answer=answer, question=question)
    chosen = refine_line(lines, base, answer=answer, question=question)
    assert chosen is not None
    assert chosen.start == base.start


def test_passage_about_a_survey_does_not_support_a_homework_question() -> None:
    survey = [
        _line(
            0, 10.0, "attendance survey feedback", "Please give feedback on the attendance survey."
        ),
        _line(
            1, 16.0, "satisfaction with captions", "Tell us your satisfaction with the captions."
        ),
    ]
    homework = [
        _line(0, 30.0, "宿題の提出方法です", "This is the homework submission method."),
    ]
    question = "What does the lecturer say about homework submission?"
    answer = "Submit the **homework** on the course site. There is also an attendance survey."
    assert passage_supports(homework, question=question, answer=answer)
    assert not passage_supports(survey, question=question, answer=answer)
