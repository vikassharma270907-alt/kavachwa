#!/usr/bin/env python3
"""Write YouTube captions (SRT) for FINAL_DEMO_VIDEO.mp4 from the narration text.

Speech blocks are found with ffmpeg silencedetect on the rendered video (one block per
slide), then each slide's caption text is split into sentences and timed in proportion
to their length inside the block.

Usage: python make_captions.py  ->  FINAL_DEMO_VIDEO.srt
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VIDEO = ROOT / "FINAL_DEMO_VIDEO.mp4"
OUT = ROOT / "FINAL_DEMO_VIDEO.srt"
SCRIPT = json.loads((ROOT / "demo_script.json").read_text(encoding="utf-8"))
DURATIONS = json.loads((ROOT / "audio" / "durations.json").read_text(encoding="utf-8"))


def speech_blocks(min_gap: float) -> list[tuple[float, float]]:
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(VIDEO), "-vn",
         "-af", f"silencedetect=noise=-40dB:d={min_gap}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", res.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", res.stderr)]
    total = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(VIDEO)],
        capture_output=True, text=True, check=True).stdout.strip())
    blocks, cursor = [], 0.0
    for s, e in zip(starts, ends + [total]):
        if s - cursor > 0.3:
            blocks.append((cursor, s))
        cursor = e
    if total - cursor > 0.3:
        blocks.append((cursor, total))
    return blocks


def stamp(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out: list[str] = []
    for part in parts:
        # Keep cues readable: split long sentences at a comma near the middle.
        if len(part) > 90 and "," in part:
            mid = len(part) // 2
            cut = min((m.start() for m in re.finditer(",", part)), key=lambda i: abs(i - mid))
            out += [part[:cut + 1].strip(), part[cut + 1:].strip()]
        else:
            out.append(part)
    return [p for p in out if p]


def slide_blocks(count: int) -> list[tuple[float, float]]:
    """Group speech into one block per slide: the count-1 longest silences are the slide changes."""
    pieces = speech_blocks(0.4)
    if len(pieces) < count:
        raise RuntimeError(f"found {len(pieces)} speech blocks for {count} slides")
    gaps = sorted(range(len(pieces) - 1), key=lambda i: pieces[i + 1][0] - pieces[i][1], reverse=True)
    cuts = sorted(gaps[:count - 1])
    blocks, first = [], 0
    for cut in cuts + [len(pieces) - 1]:
        blocks.append((pieces[first][0], pieces[cut][1]))
        first = cut + 1
    return blocks


def main() -> int:
    slides = SCRIPT["slides"]
    blocks = slide_blocks(len(slides))
    planned = [float(s["duration_seconds"]) for s in DURATIONS["slides"]]
    for (a, b), want in zip(blocks, planned):
        if abs((b - a) - want) > 1.5:
            print(f"warning: block {a:.1f}-{b:.1f}s differs from the narration length {want:.1f}s")
    cues = []
    for slide, (start, end) in zip(slides, blocks):
        parts = sentences(slide["narration"])
        weights = [len(p) for p in parts]
        total = sum(weights)
        t = start
        for part, w in zip(parts, weights):
            d = (end - start) * w / total
            cues.append((t, t + d, part))
            t += d
    lines = []
    for i, (a, b, text) in enumerate(cues, start=1):
        lines += [str(i), f"{stamp(a)} --> {stamp(b)}", text, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT.name}: {len(cues)} cues across {len(blocks)} blocks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
