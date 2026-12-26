"""Clearing caches and resetting settings: the three choices the installer, the
uninstaller and the settings page all offer (the installer does the same deletions
in Pascal, tools/cowatch.iss; keep the lists in step).

- playback: HLS segments, seek thumbnails, downloaded torrents.
- subtitles: the subtitle cache. The host's own fonts (data/fonts) stay.
- reset: settings, gate, co-hosts and the room key back to first-run. Old links die.
"""

from __future__ import annotations

import shutil
from pathlib import Path

PLAYBACK_DIRS = ("hls", "thumbs", "torrents")
SUBTITLE_DIRS = ("subs",)
RESET_FILES = ("settings.json", "gate.json", "access_key.txt", "addons.json",
               "positions.json", "setup.json")


def _clear_dir(path: Path) -> tuple[int, int]:
    """Empty a folder, keep the folder. Returns (bytes freed, items that stayed)."""
    freed = failed = 0
    try:
        entries = list(path.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return 0, 0
    for entry in entries:
        try:
            size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file()) \
                if entry.is_dir() else entry.stat().st_size
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            freed += size
        except OSError:
            failed += 1
    return freed, failed


def clear_caches(data_dir: Path, playback: bool = False, subtitles: bool = False) -> dict:
    freed = failed = 0
    names = (PLAYBACK_DIRS if playback else ()) + (SUBTITLE_DIRS if subtitles else ())
    for name in names:
        got, bad = _clear_dir(data_dir / name)
        freed += got
        failed += bad
    return {"freed": freed, "failed": failed}


def reset_files(data_dir: Path) -> int:
    """Delete the settings files; returns how many could not be deleted."""
    failed = 0
    for name in RESET_FILES:
        try:
            (data_dir / name).unlink(missing_ok=True)
        except OSError:
            failed += 1
    return failed
