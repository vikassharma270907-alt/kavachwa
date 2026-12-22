#!/usr/bin/env python3
"""Probe Voicebox engines with the cloned profile and report speed per engine.

Writes demo_pipeline/audio/probe_<engine>.wav so the narration engine can be
chosen by ear. Usage: python engine_probe.py [engine ...]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:17493"
OUT = Path(__file__).resolve().parent / "audio"
TEXT = (
    "Every day, Indian D2C brands lose a quarter of their Cash on Delivery orders "
    "to returns. KavachWA stops that loss on WhatsApp, before the parcel ever ships."
)


def generate(client: httpx.Client, profile_id: str, engine: str) -> tuple[bytes, float]:
    payload: dict = {
        "profile_id": profile_id,
        "text": TEXT,
        "language": "en",
        "engine": engine,
        "normalize": True,
        "require_downloaded": True,
    }
    if engine == "qwen":
        payload["model_size"] = "1.7B"
    started = time.time()
    resp = client.post("/generate", json=payload, timeout=600.0)
    resp.raise_for_status()
    data = resp.json()
    gen_id = data["id"]
    status = str(data.get("status", "")).lower()
    while status not in ("completed", "done", "succeeded", "failed", "error", "cancelled"):
        if time.time() - started > 900:
            raise TimeoutError(f"{engine} timed out")
        time.sleep(2.0)
        status = str(client.get(f"/history/{gen_id}", timeout=30.0).json().get("status", "")).lower()
    if status in ("failed", "error", "cancelled"):
        raise RuntimeError(f"{engine} generation {status}")
    audio = client.get(f"/audio/{gen_id}", timeout=120.0)
    audio.raise_for_status()
    return audio.content, time.time() - started


def main() -> int:
    engines = sys.argv[1:] or ["luxtts", "chatterbox", "qwen"]
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    with httpx.Client(base_url=BASE, timeout=30.0) as client:
        profiles = client.get("/profiles").json()
        profile = next(p for p in profiles if p.get("voice_type") == "cloned")
        for engine in engines:
            try:
                wav, secs = generate(client, profile["id"], engine)
                path = OUT / f"probe_{engine}.wav"
                path.write_bytes(wav)
                results.append({"engine": engine, "seconds": round(secs, 1), "bytes": len(wav)})
                print(f"{engine}: {secs:.1f}s -> {path.name}", flush=True)
            except Exception as exc:  # report and continue with the next engine
                results.append({"engine": engine, "error": str(exc)[:200]})
                print(f"{engine}: FAILED {exc}", flush=True)
    (OUT / "probe_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
