"""Locale-agnostic lecture dubbing and slide-sync pipeline for OpenQuri."""

from .export import build_recording_bundle, export_recording_bundle
from .slides import SlideSegment, map_lines_to_slides
from .speech import clean_spoken_text
from .vtt import TimedCue, parse_vtt, split_long_cues

__all__ = [
    "SlideSegment",
    "TimedCue",
    "build_recording_bundle",
    "clean_spoken_text",
    "export_recording_bundle",
    "map_lines_to_slides",
    "parse_vtt",
    "split_long_cues",
]
