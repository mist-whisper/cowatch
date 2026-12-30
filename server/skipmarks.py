"""Manual skip-intro / skip-outro marks, remembered per series.

The host marks where an intro ends and where the outro starts; the marks are
kept under a series identity parsed from the file name (``Show.S01E02``,
``剧名 第2季第3集``, ``Show EP12`` ...).  When no episode pattern parses, the
parent folder plus the normalised stem is the identity, so episodes of one
folder still share marks.  No fingerprinting, no online database, no scraping:
the marks are exactly what the host set, and skipping is always a click.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

_EPISODE = re.compile(
    r"(?i)(?:s(\d{1,2})[\s._-]?e\d{1,3}|第\s*(\d{1,2})\s*季\s*第\s*\d{1,3}\s*[集话回]"
    r"|season\s*(\d{1,2})\b|ep(?:isode)?[\s._-]*\d{1,3}\b|第\s*\d{1,3}\s*[集话回])")
_NOISE = re.compile(
    r"(?i)\b(2160p|1080p|720p|480p|4k|uhd|hdr10?|dv|hevc|x26[45]|h\.?26[45]|av1|"
    r"web[- ]?dl|webrip|bluray|blu-ray|bdrip|dvdrip|hdtv|remux|proper|repack|"
    r"aac|ac3|dts|truehd|atmos|flac|mp3|10bit|8bit|chs|cht|eng|sub|dub)\b")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")


def _normalise(text: str) -> str:
    text = _NOISE.sub(" ", text)
    text = _YEAR.sub(" ", text)
    text = re.sub(r"[\[\](){}._\-+]+", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def series_key(title: str, url: str = "") -> str:
    """The identity marks are saved under for one episode file."""
    name = Path(url).name if url and "://" not in url else title
    stem = Path(name).stem or title
    match = _EPISODE.search(stem)
    if match:
        season = next((g for g in match.groups() if g), "1")
        head = _normalise(stem[:match.start()])
        if not head:  # "episode 1.mkv": the folder carries the series name
            head = _normalise(Path(url).parent.name) if url and "://" not in url else _normalise(title)
        return f"{head}|s{int(season)}"
    # No episode pattern: same folder + similar stem counts as one series.
    parent = Path(url).parent.name if url and "://" not in url else ""
    stem_key = _normalise(re.sub(r"\d+", "#", stem))
    return f"{_normalise(parent)}|{stem_key}" if parent else stem_key


class SkipMarkStore:
    """skipmarks.json in the data dir: {series_key: {introEnd, outroStart}}."""

    def __init__(self, path: Path):
        self.path = path
        self.marks: dict[str, dict] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.marks = {k: v for k, v in data.items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.marks, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, key: str) -> Optional[dict]:
        mark = self.marks.get(key)
        return dict(mark) if mark else None

    def set(self, key: str, intro_end: Optional[float], outro_start: Optional[float]) -> Optional[dict]:
        mark = {}
        if intro_end is not None and intro_end > 0:
            mark["introEnd"] = round(float(intro_end), 2)
        if outro_start is not None and outro_start > 0:
            mark["outroStart"] = round(float(outro_start), 2)
        if mark:
            self.marks[key] = mark
        else:
            self.marks.pop(key, None)
        self._save()
        return dict(mark) if mark else None

    def delete(self, key: str) -> bool:
        existed = self.marks.pop(key, None) is not None
        if existed:
            self._save()
        return existed
