#!/usr/bin/env python3
"""Synthesize the demo narration with the local Voicebox cloned voice.

For every slide in demo_script.json this script
  1. generates speech from the `tts` field (falls back to `narration`),
  2. trims leading/trailing silence and normalizes to -14 LUFS with ffmpeg,
  3. transcribes the result with Voicebox's local Whisper and scores it
     against the text, regenerating once if the score is below the threshold,
  4. records the duration in audio/durations.json.

Usage:
  python generate_voice.py                 # all slides
  python generate_voice.py --only 5,7      # regenerate some slides
  python generate_voice.py --skip-existing # keep WAVs that already exist
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
SCRIPT_PATH = ROOT / "demo_script.json"
AUDIO_DIR = ROOT / "audio"
DURATIONS_PATH = AUDIO_DIR / "durations.json"
TERMINAL = ("completed", "done", "succeeded", "failed", "error", "cancelled")


def probe_duration(wav_path: Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(wav_path)],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def normalize_wav(raw_wav: Path, out_wav: Path) -> None:
    af = (
        "silenceremove=start_periods=1:start_silence=0.08:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_silence=0.12:start_threshold=-45dB,areverse,"
        "loudnorm=I=-14:TP=-1.5:LRA=11"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_wav), "-af", af, "-ar", "48000", "-ac", "1",
         "-c:a", "pcm_s16le", str(out_wav)],
        check=True, capture_output=True,
    )


NUMBER_WORDS = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
    "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred",
    "thousand", "lakh", "and", "a", "half", "rupee", "rupees", "percent",
}
# Spelled-out acronyms come back from Whisper as one token.
ACRONYMS = {"c o d": "cod", "u p i": "upi", "n d r": "ndr", "r t o": "rto", "a i": "ai",
            "s l a": "sla", "a p i": "api", "s q": "sq", "w a": "wa", "d to c": "d2c"}


def trim_onset_blip(wav: Path, max_blip_s: float = 0.2, min_gap_s: float = 0.09) -> float:
    """Cut the short click/breath the engine emits before the first word.

    The engine starts most clips with a 0.1-0.2 s sound and then a gap; Whisper
    hears it as an extra word ("If", "This"). Returns the seconds removed.
    """
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "atrim=0:1.5,silencedetect=noise=-38dB:d=0.06",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", res.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", res.stderr)]
    if not starts or not ends or starts[0] > max_blip_s or ends[0] - starts[0] < min_gap_s:
        return 0.0
    cut = max(0.0, ends[0] - 0.04)
    tmp = wav.with_suffix(".trim.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{cut:.3f}", "-i", str(wav),
         "-af", "afade=t=in:d=0.015", "-c:a", "pcm_s16le", str(tmp)],
        check=True,
    )
    tmp.replace(wav)
    return cut


def words(text: str) -> list[str]:
    text = text.lower()
    for spaced, joined in ACRONYMS.items():
        text = re.sub(rf"\b{spaced}\b", joined, text)
    # Whisper writes numbers as digits; drop numbers on both sides so they don't count as misses.
    return [w for w in re.findall(r"[a-z0-9]+", text) if not w.isdigit() and w not in NUMBER_WORDS]


def score(expected: str, heard: str) -> float:
    return difflib.SequenceMatcher(None, words(expected), words(heard)).ratio()


def generate(client: httpx.Client, profile_id: str, text: str, language: str, engine: str) -> bytes:
    payload: dict = {
        "profile_id": profile_id,
        "text": text,
        "language": language,
        "engine": engine,
        "normalize": True,
        "require_downloaded": True,
    }
    resp = client.post("/generate", json=payload, timeout=600.0)
    if resp.status_code >= 400:
        raise RuntimeError(f"POST /generate failed ({resp.status_code}): {resp.text[:400]}")
    data = resp.json()
    gen_id = data["id"]
    started = time.time()
    status = str(data.get("status", "")).lower()
    while status not in TERMINAL:
        if time.time() - started > 900:
            raise TimeoutError(f"Voicebox generation {gen_id} timed out")
        time.sleep(2.0)
        status = str(client.get(f"/history/{gen_id}", timeout=30.0).json().get("status", "")).lower()
    if status in ("failed", "error", "cancelled"):
        raise RuntimeError(f"Voicebox generation {gen_id} ended with status {status}")
    audio = client.get(f"/audio/{gen_id}", timeout=120.0)
    audio.raise_for_status()
    return audio.content


def transcribe(client: httpx.Client, wav: Path) -> str:
    with wav.open("rb") as handle:
        resp = client.post("/transcribe", files={"file": (wav.name, handle, "audio/wav")},
                           data={"language": "en", "model": "base"}, timeout=600.0)
    resp.raise_for_status()
    data = resp.json()
    return str(data.get("text") or data.get("transcription") or "").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate slide narration with Voicebox.")
    parser.add_argument("--base-url", default=os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493"))
    parser.add_argument("--profile-name", default=os.environ.get("VOICEBOX_PROFILE_NAME"))
    parser.add_argument("--engine", default=None)
    parser.add_argument("--only", default="", help="Comma-separated slide ids to regenerate")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--min-score", type=float, default=0.85)
    parser.add_argument("--tries", type=int, default=1, help="Generations per slide when the score is low")
    args = parser.parse_args()

    script = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    engine = args.engine or script.get("engine", "luxtts")
    only = {int(x) for x in args.only.split(",") if x.strip()}
    preferred = (args.profile_name or script.get("voicebox_profile_name") or "").strip().lower()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    previous: dict[int, dict] = {}
    if DURATIONS_PATH.exists():
        try:
            previous = {int(s["id"]): s for s in json.loads(DURATIONS_PATH.read_text(encoding="utf-8"))["slides"]}
        except (KeyError, ValueError):
            previous = {}

    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=60.0) as client:
        profiles = client.get("/profiles").json()
        profile = next((p for p in profiles if str(p.get("name", "")).strip().lower() == preferred), None)
        profile = profile or next(p for p in profiles if p.get("voice_type") == "cloned")
        language = profile.get("language") or "en"
        print(f"Voicebox profile: {profile.get('name')} ({profile['id']}), engine {engine}", flush=True)

        results = []
        with tempfile.TemporaryDirectory() as tmp:
            for slide in script["slides"]:
                sid = int(slide["id"])
                spoken = slide.get("tts") or slide["narration"]
                out_wav = AUDIO_DIR / f"slide_{sid:02d}.wav"
                keep = (only and sid not in only) or (args.skip_existing and out_wav.exists())
                if keep and out_wav.exists():
                    old = previous.get(sid, {})
                    results.append({**old, "id": sid, "slug": slide["slug"], "title": slide["title"],
                                    "file": out_wav.name, "duration_seconds": round(probe_duration(out_wav), 3),
                                    "text": slide["narration"], "tts": spoken})
                    print(f"  [keep] slide {sid}", flush=True)
                    continue

                best: tuple[float, Path, str] | None = None
                # luxtts is deterministic for the same text, so extra tries only help other engines.
                for attempt in range(1, args.tries + 1):
                    raw = Path(tmp) / f"raw_{sid:02d}_{attempt}.wav"
                    norm = Path(tmp) / f"norm_{sid:02d}_{attempt}.wav"
                    started = time.time()
                    raw.write_bytes(generate(client, profile["id"], spoken, language, engine))
                    normalize_wav(raw, norm)
                    trimmed = trim_onset_blip(norm)
                    if trimmed:
                        print(f"    trimmed {trimmed:.2f}s onset blip", flush=True)
                    heard = transcribe(client, norm)
                    accuracy = score(spoken, heard)
                    print(f"  slide {sid} try {attempt}: {probe_duration(norm):.1f}s audio, "
                          f"{time.time() - started:.0f}s, accuracy {accuracy:.0%}", flush=True)
                    if best is None or accuracy > best[0]:
                        best = (accuracy, norm, heard)
                    if accuracy >= args.min_score:
                        break
                assert best is not None
                out_wav.write_bytes(best[1].read_bytes())
                results.append({
                    "id": sid, "slug": slide["slug"], "title": slide["title"], "file": out_wav.name,
                    "duration_seconds": round(probe_duration(out_wav), 3), "text": slide["narration"],
                    "tts": spoken, "accuracy": round(best[0], 3), "heard": best[2],
                })

    total = sum(r["duration_seconds"] for r in results)
    DURATIONS_PATH.write_text(json.dumps({
        "source": "voicebox", "engine": engine, "profile_name": profile.get("name"),
        "total_audio_seconds": round(total, 3), "slides": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {DURATIONS_PATH}. Total narration {total:.1f}s", flush=True)
    for r in results:
        if r.get("accuracy") is not None and r["accuracy"] < args.min_score:
            print(f"  check slide {r['id']} by ear: accuracy {r['accuracy']:.0%}; heard: {r['heard'][:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
