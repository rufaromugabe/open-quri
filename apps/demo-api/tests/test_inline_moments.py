"""Placing recording moments inside an answer. Invented answers and transcript lines."""

from uuid import uuid4

from quri_chat_core.domain.value_objects.source_document import SourceDocument

from src.infrastructure.recording_citations import place_moment_chips, split_answer_units

BASE = "https://example.test"


def moment(seconds: float, excerpt: str, label: str = "Sample lecture") -> SourceDocument:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    stamp = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
    return SourceDocument(
        source_type="material",
        media_type="video/mp4",
        title=f"{label}, {stamp}",
        excerpt=excerpt,
        material_id=uuid4(),
        document_type="link",
        source_uri=f"{BASE}/courses/sample/lectures/lecture-01/recording?t={seconds:.2f}",
    )


ANSWER = """In the sample lecture, the lecturer explains how homework is submitted.

- Write your results in the answer.md file and push them to GitHub.
- Then submit the repository URL on Omni Campus under the Quiz section.
- The deadline is 5:00 PM on the following Monday.
"""


def test_chip_goes_after_the_sentence_the_cited_line_supports() -> None:
    citations = [
        moment(5967.0, "Write your results in answer dot md and push them to GitHub."),
        moment(7340.0, "Submit the repository URL from the Quiz section on Omni Campus."),
    ]
    text, placed = place_moment_chips(ANSWER, citations, "How do I submit homework?")
    assert placed == {0, 1}
    assert (
        "push them to GitHub. [1:39:27]"
        "(/courses/sample/lectures/lecture-01/recording?t=5967.00#quri-moment)"
    ) in text
    assert (
        "Quiz section. [2:02:20]"
        "(/courses/sample/lectures/lecture-01/recording?t=7340.00#quri-moment)"
    ) in text
    assert text.count("#quri-moment") == 2
    # The chip link is relative, so it opens in the app on any host.
    assert BASE not in text


def test_one_chip_per_sentence_and_duplicate_moments_are_dropped() -> None:
    line = "Write your results in answer dot md and push them to GitHub."
    citations = [moment(5967.0, line), moment(5967.0, line), moment(5970.0, line)]
    text, placed = place_moment_chips(ANSWER, citations, "How do I submit homework?")
    assert text.count("#quri-moment") == 1
    assert placed == {0}


def test_unmatched_moment_is_left_for_the_citation_list() -> None:
    citations = [moment(100.0, "Today we talk about the weather forecast.")]
    text, placed = place_moment_chips(ANSWER, citations, "How do I submit homework?")
    assert text == ANSWER
    assert placed == set()


def test_not_covered_answer_gets_no_chips() -> None:
    answer = "This lecture does not cover that topic."
    text, placed = place_moment_chips(answer, [moment(10.0, "topic lecture cover")], "pasta?")
    assert text == answer
    assert placed == set()


def test_chip_goes_after_the_closing_punctuation_of_a_bold_sentence() -> None:
    answer = "The lecturer says **submit the repository URL on Omni Campus**."
    text, placed = place_moment_chips(
        answer,
        [moment(60.0, "Submit the repository URL on Omni Campus.")],
        "Where do I submit?",
    )
    assert placed == {0}
    assert text == (
        "The lecturer says **submit the repository URL on Omni Campus**. "
        "[1:00](/courses/sample/lectures/lecture-01/recording?t=60.00#quri-moment)"
    )


def test_headings_and_code_blocks_are_not_chip_positions() -> None:
    answer = "### Omni Campus Quiz section\n\n```\nOmni Campus Quiz section\n```\n\nPlain text."
    units = split_answer_units(answer)
    assert [u.text.strip() for u in units] == ["Plain text."]


def test_japanese_and_spanish_sentences_split_on_their_punctuation() -> None:
    units = split_answer_units("最初のステップは課題を見極めることです。次は材料を集めます。")
    assert len(units) == 2
    units = split_answer_units("El primer paso es identificar el problema. Luego se reúnen datos.")
    assert len(units) == 2


def test_range_moment_renders_range_label_and_end_param() -> None:
    doc = SourceDocument(
        source_type="material",
        media_type="video/mp4",
        title="Sample lecture, 12:40\u201313:25",
        excerpt="Write your results in answer dot md and push them to GitHub.",
        material_id=uuid4(),
        document_type="link",
        source_uri=f"{BASE}/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00",
    )
    text, placed = place_moment_chips(ANSWER, [doc], "How do I submit homework?")
    assert placed == {0}
    assert (
        "push them to GitHub. [12:40\u201313:25]"
        "(/courses/sample/lectures/lecture-01/recording?t=760.00&end=805.00#quri-moment)"
    ) in text
