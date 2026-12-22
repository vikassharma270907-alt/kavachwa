#!/usr/bin/env python3
"""Transcribe WAV files with Voicebox's local Whisper and score word accuracy.

Used as an intelligibility check for generated narration.
Usage: python transcribe_check.py "<expected text>" file.wav [file.wav ...]
"""

from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:17493"


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def main() -> int:
    expected, files = sys.argv[1], sys.argv[2:]
    with httpx.Client(base_url=BASE, timeout=600.0) as client:
        for name in files:
            path = Path(name)
            with path.open("rb") as handle:
                resp = client.post("/transcribe", files={"file": (path.name, handle, "audio/wav")},
                                   data={"language": "en", "model": "base"})
            resp.raise_for_status()
            data = resp.json()
            text = data.get("text") or data.get("transcription") or str(data)
            ratio = difflib.SequenceMatcher(None, words(expected), words(text)).ratio()
            print(f"{path.name}: accuracy {ratio:.2%}\n  heard: {text.strip()[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
