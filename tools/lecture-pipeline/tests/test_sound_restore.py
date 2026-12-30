"""Original non-speech sounds: candidate search, classification rules and mixing."""

from __future__ import annotations

import builtins

import numpy as np
import pytest

from quri_lecture_pipeline import sound_restore as sr


def _noise(seconds: float, db: float, sr_: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(int(seconds * sr_)) * 10 ** (db / 20)).astype(np.float32)


def _tone(seconds: float, freq: float, db: float, sr_: int) -> np.ndarray:
    t = np.arange(int(seconds * sr_)) / sr_
    return (np.sin(2 * np.pi * freq * t) * 10 ** (db / 20) * np.sqrt(2)).astype(np.float32)


def _probs(seconds: float, speech: list[tuple[float, float]]) -> np.ndarray:
    n = int(seconds / sr.FRAME)
    p = np.full(n, 0.02, dtype=np.float32)
    for a, b in speech:
        p[int(a / sr.FRAME) : int(b / sr.FRAME)] = 0.95
    return p


def _scene(sound: np.ndarray | None, at: float, total: float = 20.0) -> np.ndarray:
    x = _noise(total, -70, sr.DET_SR)
    # Two "speech" stretches, 2-6 s and 12-16 s.
    for a, b in ((2.0, 6.0), (12.0, 16.0)):
        x[int(a * sr.DET_SR) : int(b * sr.DET_SR)] += _tone(b - a, 180, -25, sr.DET_SR)
    if sound is not None:
        s = int(at * sr.DET_SR)
        x[s : s + len(sound)] += sound
    return x


SPEECH = [(2.0, 6.0), (12.0, 16.0)]


def test_sound_in_gap_is_a_candidate():
    sound = _tone(2.0, 660, -35, sr.DET_SR)
    cands, floor = sr.find_candidates(_scene(sound, 8.0), _probs(20.0, SPEECH))
    assert floor < -60
    hits = [c for c in cands if not c.reason]
    assert len(hits) == 1
    assert 7.8 <= hits[0].start <= 8.1
    assert 9.9 <= hits[0].end <= 10.3


def test_quiet_gap_gives_no_candidate():
    cands, _ = sr.find_candidates(_scene(None, 0), _probs(20.0, SPEECH))
    assert cands == []


def test_short_click_is_rejected():
    click = _tone(0.08, 2000, -25, sr.DET_SR)
    cands, _ = sr.find_candidates(_scene(click, 8.0), _probs(20.0, SPEECH))
    assert cands and all(c.reason.startswith("too short") for c in cands)


def test_sound_under_speech_is_not_a_candidate():
    sound = _tone(2.0, 660, -30, sr.DET_SR)
    cands, _ = sr.find_candidates(_scene(sound, 3.0), _probs(20.0, SPEECH))
    assert all(c.reason for c in cands) or not cands
    assert not [c for c in cands if c.start < 6.0 and c.end > 3.0 and not c.reason]


def test_speech_edges_are_padded():
    # A sound right after speech ends is inside the padding and must not be picked.
    sound = _tone(1.2, 660, -30, sr.DET_SR)
    probs = _probs(20.0, SPEECH)
    mask = sr.speech_mask(probs)
    assert mask[int(6.2 / sr.FRAME)]
    assert not mask[int(7.0 / sr.FRAME)]
    cands, _ = sr.find_candidates(_scene(sound, 6.05), probs)
    assert not [c for c in cands if not c.reason and c.start < 6.3]


class _FakeYamnet:
    def __init__(self, scores: dict[int, float]):
        self.scores = scores

    def run(self, _outputs, feed):
        n = max(1, len(feed["waveform"]) // 7680)
        out = np.zeros((n, 521), dtype=np.float32)
        for k, v in self.scores.items():
            out[:, k] = v
        return [out]


def _cand() -> sr.Candidate:
    return sr.Candidate(start=8.0, end=10.0, level_db=-35, floor_db=-70, vad_max=0.02)


AUDIO = np.zeros(20 * sr.DET_SR, dtype=np.float32)


@pytest.mark.parametrize(
    ("scores", "accepted", "reason"),
    [
        ({132: 0.8, 148: 0.4}, True, "kept"),
        ({62: 0.7}, True, "kept"),
        ({498: 0.6, 453: 0.5}, True, "kept"),
        ({132: 0.8, 24: 0.5}, False, "voice"),
        ({132: 0.7, 0: 0.3}, False, "voice"),
        ({380: 0.8}, False, "no clear meaningful sound"),
        ({132: 0.35, 494: 0.6}, False, "uncertain or unwanted sound"),
        ({385: 0.6, 475: 0.5}, False, "no clear meaningful sound"),
    ],
)
def test_classification_rules(scores, accepted, reason):
    c = _cand()
    sr.classify(c, AUDIO, _FakeYamnet(scores))
    assert c.accepted is accepted
    assert c.reason == reason


def test_missing_onnxruntime_is_reported(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise ImportError("no onnxruntime")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(sr.SoundsUnavailable, match="onnxruntime"):
        sr._session("silero_vad.onnx")
    assert sr.detect_for_pipeline(sr.Path("/nonexistent.wav")) is None


def _dub(total: float = 20.0) -> np.ndarray:
    d = np.zeros(int(total * sr.SR), dtype=np.float32)
    for a, b in SPEECH:
        d[int(a * sr.SR) : int(b * sr.SR)] = _tone(b - a, 220, -20, sr.SR)
    return d


def test_restore_places_sound_in_silence_only():
    dub = _dub()
    original = _noise(20.0, -80, sr.SR)
    original[int(8 * sr.SR) : int(10 * sr.SR)] += _tone(2.0, 660, -30, sr.SR)
    out, report = sr.restore_sounds(dub, original, [(8.0, 10.0)])
    assert report[0]["placed"]
    mid = slice(int(8.5 * sr.SR), int(9.5 * sr.SR))
    assert np.abs(out[mid]).max() > 0.01
    # Dubbed speech is untouched.
    for a, b in SPEECH:
        s = slice(int(a * sr.SR), int(b * sr.SR))
        assert np.array_equal(out[s], dub[s])
    # Outside the sound nothing changes.
    assert np.array_equal(out[: int(7.9 * sr.SR)], dub[: int(7.9 * sr.SR)])
    assert np.array_equal(out[int(10.1 * sr.SR) :], dub[int(10.1 * sr.SR) :])
    assert len(out) == len(dub)
    assert np.abs(out).max() <= 1.0


def test_restore_trims_sound_that_runs_into_dubbed_line():
    dub = _dub()
    original = _noise(20.0, -80, sr.SR)
    original[int(9 * sr.SR) : int(13 * sr.SR)] += _tone(4.0, 660, -30, sr.SR)
    out, report = sr.restore_sounds(dub, original, [(9.0, 13.0)])
    placed = report[0]["placed"]
    assert len(placed) == 1
    assert placed[0][1] <= 12.0
    s = slice(int(12.0 * sr.SR), int(16.0 * sr.SR))
    assert np.array_equal(out[s], dub[s])


def test_restore_drops_sound_fully_covered_by_dubbed_voice():
    dub = _dub()
    original = _noise(20.0, -80, sr.SR) + 0.1
    out, report = sr.restore_sounds(dub, original, [(13.0, 15.0)])
    assert report[0]["placed"] == []
    assert np.array_equal(out, dub)


def test_fades_and_no_clipping():
    dub = _dub()
    original = np.zeros(int(20 * sr.SR), dtype=np.float32)
    original[int(8 * sr.SR) : int(10 * sr.SR)] = 0.99
    out, _ = sr.restore_sounds(dub, original, [(8.0, 10.0)], gain_db=6.0)
    assert np.abs(out).max() <= sr.PEAK_LIMIT + 1e-3
    a = int(8.0 * sr.SR)
    assert abs(out[a]) < 0.05
    assert abs(out[a - 1]) < 1e-6


def test_describe_sounds_lists_kept():
    c = _cand()
    c.accepted = True
    c.kind = "music"
    c.keep_score = 0.8
    text = sr.describe_sounds([c])
    assert "0:08-0:10" in text and "music" in text
    assert "none restored" in sr.describe_sounds([])
