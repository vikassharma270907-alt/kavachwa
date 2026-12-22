#!/usr/bin/env python3
"""Synthesize KavachWA slide narration using local Voicebox cloned voice API.

Normalizes every slide WAV to -14 LUFS with silence trimming via ffmpeg and
records exact durations via ffprobe into demo_pipeline/audio/durations.json.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
SCRIPT_PATH = ROOT / "demo_script.json"
AUDIO_DIR = ROOT / "audio"
DURATIONS_PATH = AUDIO_DIR / "durations.json"


def probe_duration(wav_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())


def normalize_wav(raw_wav: Path, out_wav: Path) -> None:
    af = (
        "silenceremove=start_periods=1:start_silence=0.08:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_silence=0.12:start_threshold=-45dB,areverse,"
        "loudnorm=I=-14:TP=-1.5:LRA=11"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_wav),
            "-af",
            af,
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        check=True,
        capture_output=True,
    )


def pick_profile(profiles: list[dict], preferred_name: str | None) -> dict:
    if not profiles:
        raise RuntimeError("Voicebox returned zero voice profiles.")
    if preferred_name:
        target = preferred_name.strip().lower()
        for p in profiles:
            if str(p.get("name", "")).strip().lower() == target:
                return p
    for p in profiles:
        if p.get("voice_type") == "cloned":
            return p
    return profiles[0]


def synthesize_slide(client: httpx.Client, profile_id: str, text: str, language: str, out_raw: Path, engine: str = "luxtts") -> None:
    payload = {
        "profile_id": profile_id,
        "text": text,
        "language": language or "en",
        "engine": engine,
        "model_size": None if engine == "luxtts" else "1.7B",
        "normalize": True,
    }
    resp = client.post("/generate", json=payload, timeout=180.0)
    if resp.status_code >= 400:
        raise RuntimeError(f"POST /generate failed ({resp.status_code}): {resp.text[:500]}")

    ctype = resp.headers.get("content-type", "").lower()
    if "audio/" in ctype or resp.content[:4] == b"RIFF":
        out_raw.write_bytes(resp.content)
        return

    data = resp.json()
    audio_url = data.get("audio_url") or data.get("url")
    if audio_url:
        dl = client.get(audio_url, timeout=60.0)
        dl.raise_for_status()
        out_raw.write_bytes(dl.content)
        return

    audio_path = data.get("audio_path") or data.get("file_path")
    if audio_path and Path(audio_path).exists():
        out_raw.write_bytes(Path(audio_path).read_bytes())
        return

    gen_id = data.get("id")
    if gen_id:
        deadline = time.time() + 420.0
        status = str(data.get("status", "")).lower()
        poll_n = 0
        while status not in ("completed", "done", "succeeded", "failed", "error", "cancelled"):
            if time.time() > deadline:
                raise TimeoutError(f"Voicebox generation {gen_id} timed out (last status={status}).")
            time.sleep(2.5)
            poll_n += 1
            st_resp = client.get(f"/history/{gen_id}", timeout=30.0)
            if st_resp.status_code == 200 and "application/json" in st_resp.headers.get("content-type", "").lower():
                st_data = st_resp.json()
                status = str(st_data.get("status", "")).lower()
                if poll_n % 6 == 0:
                    print(f"    ... polling {gen_id[:8]} status={status} ({int(poll_n*2.5)}s)", flush=True)
                if status in ("failed", "error", "cancelled"):
                    raise RuntimeError(f"Voicebox generation {gen_id} failed: {st_data.get('error') or st_data}")
            else:
                r = client.get(f"/audio/{gen_id}", timeout=30.0)
                if r.status_code == 200 and r.content[:4] == b"RIFF":
                    out_raw.write_bytes(r.content)
                    return

        if status in ("failed", "error", "cancelled"):
            raise RuntimeError(f"Voicebox generation {gen_id} failed: {data.get('error') or data}")

        r = client.get(f"/audio/{gen_id}", timeout=60.0)
        if r.status_code == 200 and (r.content[:4] == b"RIFF" or "audio/" in r.headers.get("content-type", "").lower()):
            out_raw.write_bytes(r.content)
            return
        raise RuntimeError(f"GET /audio/{gen_id} returned {r.status_code}: {r.text[:300]}")

    raise RuntimeError(f"Could not extract audio from /generate response: {json.dumps(data)[:400]}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate slide WAV files via local Voicebox.")
    parser.add_argument("--base-url", default=os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493"))
    parser.add_argument("--profile-name", default=os.environ.get("VOICEBOX_PROFILE_NAME"))
    parser.add_argument("--engine", default=os.environ.get("VOICEBOX_ENGINE", "luxtts"))
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()

    script = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    preferred = args.profile_name or script.get("voicebox_profile_name")
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30.0) as client:
        profiles = client.get("/profiles").json()
        profile = pick_profile(profiles, preferred)
        profile_id = profile["id"]
        language = profile.get("language") or "en"
        print(f"Using Voicebox profile: {profile.get('name')} (id={profile_id}, type={profile.get('voice_type')}, lang={language})")

        results = []
        total_audio_s = 0.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for slide in script["slides"]:
                sid = int(slide["id"])
                out_name = f"slide_{sid:02d}.wav"
                out_wav = AUDIO_DIR / out_name
                if args.skip_existing and out_wav.exists() and out_wav.stat().st_size > 1000:
                    dur = probe_duration(out_wav)
                    print(f"  [skip] {out_name}: {dur:.2f}s")
                else:
                    raw_wav = tmp_dir / f"raw_{sid:02d}.wav"
                    t0 = time.time()
                    synthesize_slide(client, profile_id, slide["narration"], language, raw_wav, engine=args.engine)
                    normalize_wav(raw_wav, out_wav)
                    dur = probe_duration(out_wav)
                    print(f"  [done] {out_name}: {dur:.2f}s (gen in {time.time()-t0:.1f}s)")
                total_audio_s += dur
                results.append(
                    {
                        "id": sid,
                        "slug": slide["slug"],
                        "title": slide["title"],
                        "file": out_name,
                        "duration_seconds": round(dur, 3),
                        "text": slide["narration"],
                    }
                )

    padded_total_s = total_audio_s + 0.5 * len(results)
    payload = {
        "source": "voicebox",
        "voicebox_url": args.base_url,
        "profile_name": profile.get("name"),
        "profile_id": profile_id,
        "total_audio_seconds": round(total_audio_s, 3),
        "total_video_estimate_seconds": round(padded_total_s, 3),
        "slides": results,
    }
    DURATIONS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved {DURATIONS_PATH}")
    print(f"Total narration: {total_audio_s:.2f}s | Est. video (+0.5s/slide): {padded_total_s:.2f}s")
    if padded_total_s >= 210:
        print(f"WARNING: Est. video {padded_total_s:.2f}s >= 210s (3m30s) target!", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
