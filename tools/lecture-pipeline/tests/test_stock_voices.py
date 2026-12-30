from pathlib import Path

from quri_lecture_pipeline.gpu import tts_engine


def _wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF")


def test_cached_voices_are_used(tmp_path: Path) -> None:
    image = tmp_path / "image"
    cached = tmp_path / "cached"
    _wav(cached / "voice_01.wav")
    assert tts_engine.prepare_stock_voices(image, cached) == cached


def test_empty_cached_folder_is_filled_from_image(tmp_path: Path) -> None:
    image = tmp_path / "image"
    cached = tmp_path / "cached"
    cached.mkdir()
    _wav(image / "voice_01.wav")
    _wav(image / "voice_02.wav")
    result = tts_engine.prepare_stock_voices(image, cached)
    assert result == cached
    assert (cached / "voice_01.wav").is_file()
    assert (cached / "voice_02.wav").is_file()
    assert tts_engine.stock_voice_path(result, 1).name == "voice_01.wav"


def test_downloads_when_no_voices_exist(tmp_path: Path, monkeypatch) -> None:
    import urllib.request

    calls: list[str] = []

    def fake_retrieve(url: str, dest: Path) -> None:
        calls.append(url)
        Path(dest).write_bytes(b"RIFF")

    monkeypatch.setattr(urllib.request, "urlretrieve", fake_retrieve)
    result = tts_engine.prepare_stock_voices(tmp_path / "image", tmp_path / "cached")
    assert (result / "voice_01.wav").is_file()
    assert len(calls) == len(tts_engine.STOCK_VOICE_NUMBERS)
