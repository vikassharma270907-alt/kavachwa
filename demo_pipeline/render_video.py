#!/usr/bin/env python3
"""Turn demo_deck_base.pptx into the narrated, animated demo video with PowerPoint.

Through PowerPoint COM this script
  * swaps icon placeholders (I|...) for SVG icons and poster frames (C|...) for
    auto-playing screen recordings,
  * adds each slide's narration WAV and starts it with the slide,
  * builds the animation timeline from shape names (A|t|effect, R|t_in|t_out),
  * sets fade transitions and per-slide timings from the narration and clip lengths,
  * saves demo_deck.pptx, exports PNG previews and renders FINAL_DEMO_VIDEO.mp4
    with PowerPoint's own video export (1080p, 30 fps).

Usage: python render_video.py [--no-video] [--slides 1,5]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE_DECK = ROOT / "demo_deck_base.pptx"
FINAL_DECK = ROOT / "demo_deck.pptx"
OUTPUT_MP4 = ROOT / "FINAL_DEMO_VIDEO.mp4"
PREVIEW_DIR = ROOT / "previews"
AUDIO_DIR = ROOT / "audio"
ICON_DIR = ROOT / "assets" / "icons"
CLIPS_DIR = ROOT / "clips"

# PowerPoint / Office constants (read from the type library on this machine).
EFFECT_IDS = {"fade": 10, "rise": 39, "zoom": 48, "wipe": 22}
EFFECT_SECONDS = {"fade": 0.45, "rise": 0.55, "zoom": 0.5, "wipe": 0.6}
MEDIA_PLAY = 83
WITH_PREVIOUS = 2
DIRECTION_LEFT = 4
FADE_SMOOTHLY = 3849
SEND_TO_BACK = 1
MSO_TRUE = -1

SLIDE_PAD_S = 0.6  # silence after each narration
TRANSITION_S = 0.4


def ffprobe_seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def parse_tags(slide) -> list[tuple[object, list[str]]]:
    items = []
    for i in range(1, slide.Shapes.Count + 1):
        shape = slide.Shapes.Item(i)
        parts = str(shape.Name).split("|")
        if parts[0] in {"A", "I", "R", "C"} and len(parts) >= 2:
            items.append((shape, parts))
    return items


def clear_sequence(slide) -> None:
    seq = slide.TimeLine.MainSequence
    while seq.Count > 0:
        seq.Item(1).Delete()


def add_entrance(seq, shape, t: float, effect: str):
    eff = seq.AddEffect(shape, EFFECT_IDS.get(effect, 10), 0, WITH_PREVIOUS)
    eff.Timing.TriggerDelayTime = max(0.0, t)
    eff.Timing.Duration = EFFECT_SECONDS.get(effect, 0.45)
    if effect == "wipe":
        try:
            eff.EffectParameters.Direction = DIRECTION_LEFT
        except Exception:  # some shapes ignore the direction
            pass
    return eff


def build_slide(slide, index: int, narration: dict | None) -> float:
    """Apply media, icons and animations to one slide; return its duration in seconds."""
    clip_seconds = 0.0
    entrances: list[tuple[float, object, str]] = []
    rings: list[tuple[float, float, object]] = []
    movie = None

    for shape, parts in parse_tags(slide):
        kind = parts[0]
        if kind == "I":
            svg = ICON_DIR / parts[1]
            left, top, width, height = shape.Left, shape.Top, shape.Width, shape.Height
            pic = slide.Shapes.AddPicture(str(svg), False, True, left, top, width, height)
            pic.Name = f"A|{parts[2]}|{parts[3]}"
            shape.Delete()
            entrances.append((float(parts[2]), pic, parts[3]))
        elif kind == "C":
            clip = CLIPS_DIR / f"{parts[1]}.mp4"
            clip_seconds = ffprobe_seconds(clip)
            left, top, width, height = shape.Left, shape.Top, shape.Width, shape.Height
            movie = slide.Shapes.AddMediaObject2(str(clip), False, True, left, top, width, height)
            movie.Name = f"clip {parts[1]}"
            movie.ZOrder(SEND_TO_BACK)
            play = movie.AnimationSettings.PlaySettings
            play.PlayOnEntry = MSO_TRUE
            play.HideWhileNotPlaying = 0
            play.LoopUntilStopped = 0
            play.RewindMovie = 0
            shape.Delete()
        elif kind == "A":
            entrances.append((float(parts[1]), shape, parts[2]))
        elif kind == "R":
            rings.append((float(parts[1]), float(parts[2]), shape))

    audio = None
    narration_seconds = 0.0
    if narration:
        wav = AUDIO_DIR / narration["file"]
        narration_seconds = float(narration["duration_seconds"])
        audio = slide.Shapes.AddMediaObject2(str(wav), False, True, -120, -120, 24, 24)
        audio.Name = f"narration {index}"
        # PowerPoint centres new media regardless of the requested position; park it off-slide.
        audio.Left = -audio.Width - 60
        audio.Top = -audio.Height - 60
        play = audio.AnimationSettings.PlaySettings
        play.PlayOnEntry = MSO_TRUE
        play.HideWhileNotPlaying = MSO_TRUE

    clear_sequence(slide)
    seq = slide.TimeLine.MainSequence
    if audio is not None:
        seq.AddEffect(audio, MEDIA_PLAY, 0, WITH_PREVIOUS)
    if movie is not None:
        seq.AddEffect(movie, MEDIA_PLAY, 0, WITH_PREVIOUS)
    for t, shape, effect in sorted(entrances, key=lambda item: item[0]):
        add_entrance(seq, shape, t, effect)
    for t_in, t_out, shape in rings:
        add_entrance(seq, shape, t_in, "fade")
        out = seq.AddEffect(shape, EFFECT_IDS["fade"], 0, WITH_PREVIOUS)
        out.Exit = MSO_TRUE
        out.Timing.TriggerDelayTime = max(t_in + 0.6, t_out)
        out.Timing.Duration = 0.35

    duration = max(narration_seconds + SLIDE_PAD_S, clip_seconds + 0.25) + TRANSITION_S
    tr = slide.SlideShowTransition
    tr.EntryEffect = FADE_SMOOTHLY
    tr.Duration = TRANSITION_S
    tr.AdvanceOnClick = 0
    tr.AdvanceOnTime = MSO_TRUE
    tr.AdvanceTime = round(duration, 2)
    return duration


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the demo video with PowerPoint.")
    parser.add_argument("--no-video", action="store_true", help="Build the deck and previews only")
    parser.add_argument("--slides", default="", help="Comma-separated slide numbers to keep (for test renders)")
    parser.add_argument("--output", type=Path, default=OUTPUT_MP4)
    args = parser.parse_args()

    import win32com.client  # type: ignore

    durations = json.loads((AUDIO_DIR / "durations.json").read_text(encoding="utf-8"))
    by_id = {int(s["id"]): s for s in durations["slides"]}
    keep = {int(x) for x in args.slides.split(",") if x.strip()}

    ppt = win32com.client.Dispatch("PowerPoint.Application")
    pres = ppt.Presentations.Open(str(BASE_DECK.resolve()), ReadOnly=False, Untitled=False, WithWindow=False)
    try:
        total = 0.0
        count = pres.Slides.Count
        for index in range(count, 0, -1):
            if keep and index not in keep:
                pres.Slides.Item(index).Delete()
        for position in range(1, pres.Slides.Count + 1):
            slide = pres.Slides.Item(position)
            original_index = sorted(keep)[position - 1] if keep else position
            seconds = build_slide(slide, original_index, by_id.get(original_index))
            total += seconds
            print(f"slide {original_index}: {seconds:.1f}s", flush=True)
        print(f"estimated video length {total:.1f}s ({int(total // 60)}m {total % 60:04.1f}s)", flush=True)

        target_deck = FINAL_DECK if not keep else ROOT / "demo_deck_test.pptx"
        if target_deck.exists():
            target_deck.unlink()
        pres.SaveAs(str(target_deck.resolve()))
        PREVIEW_DIR.mkdir(exist_ok=True)
        for position in range(1, pres.Slides.Count + 1):
            original_index = sorted(keep)[position - 1] if keep else position
            pres.Slides.Item(position).Export(str((PREVIEW_DIR / f"slide_{original_index:02d}.png").resolve()),
                                              "PNG", 1920, 1080)
        print(f"saved {target_deck.name} and previews", flush=True)

        if args.no_video:
            return 0
        output = args.output if not keep else ROOT / "demo_test.mp4"
        if output.exists():
            output.unlink()
        pres.CreateVideo(str(output.resolve()), True, 5, 1080, 30, 90)
        started = time.time()
        while True:
            status = int(pres.CreateVideoStatus)  # 1 in progress, 2 queued, 3 done, 4 failed
            if status == 3:
                break
            if status == 4:
                raise RuntimeError("PowerPoint CreateVideo failed")
            if time.time() - started > 1800:
                raise TimeoutError("PowerPoint CreateVideo took over 30 minutes")
            time.sleep(3)
        print(f"rendered {output.name} in {time.time() - started:.0f}s; length {ffprobe_seconds(output):.1f}s", flush=True)
        return 0
    finally:
        pres.Close()
        try:
            if ppt.Presentations.Count == 0:
                ppt.Quit()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
