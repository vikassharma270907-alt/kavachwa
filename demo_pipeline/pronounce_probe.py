#!/usr/bin/env python3
"""Try spellings of hard words with the cloned voice and report what Whisper hears.

Usage: python pronounce_probe.py
Writes audio/pron_<n>.wav and prints the transcript for each variant.
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:17493"
OUT = Path(__file__).resolve().parent / "audio"
VARIANTS = [
    "Out for delivery, the courier reports a failed attempt.",
    "Out for delivery, the kurrier reports a failed attempt.",
    "Out for delivery, the delivery partner reports a failed attempt, and books a re-attempt.",
    "The buyer replies with a Hing-lish voice note.",
    "The buyer replies with a Hindi English voice note.",
]


def generate(client: httpx.Client, profile_id: str, text: str) -> bytes:
    data = client.post("/generate", json={
        "profile_id": profile_id, "text": text, "language": "en", "engine": "luxtts",
        "normalize": True, "require_downloaded": True,
    }, timeout=600.0).json()
    gen_id, started = data["id"], time.time()
    status = str(data.get("status", "")).lower()
    while status not in ("completed", "done", "succeeded", "failed", "error", "cancelled"):
        if time.time() - started > 600:
            raise TimeoutError(text)
        time.sleep(1.5)
        status = str(client.get(f"/history/{gen_id}", timeout=30.0).json().get("status", "")).lower()
    if status in ("failed", "error", "cancelled"):
        raise RuntimeError(f"generation {status}: {text}")
    audio = client.get(f"/audio/{gen_id}", timeout=120.0)
    audio.raise_for_status()
    return audio.content


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=BASE, timeout=60.0) as client:
        profile = next(p for p in client.get("/profiles").json() if p.get("voice_type") == "cloned")
        for n, text in enumerate(VARIANTS, start=1):
            path = OUT / f"pron_{n}.wav"
            path.write_bytes(generate(client, profile["id"], text))
            with path.open("rb") as handle:
                heard = client.post("/transcribe", files={"file": (path.name, handle, "audio/wav")},
                                    data={"language": "en", "model": "base"}, timeout=600.0).json()
            print(f"[{n}] said:  {text}\n    heard: {(heard.get('text') or heard).strip()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
