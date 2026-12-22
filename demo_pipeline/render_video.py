#!/usr/bin/env python3
"""Render KavachWA FINAL_DEMO_VIDEO.mp4 from demo_deck.pptx + slide WAV narration.

Primary path: MS PowerPoint COM native video export (1080p, 30fps, H.264, AAC).
Fallback path: PowerPoint PNG export (or slide renders) + ffmpeg crossfade concat.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DECK_PATH = ROOT / "demo_deck.pptx"
AUDIO_DIR = ROOT / "audio"
DURATIONS_PATH = AUDIO_DIR / "durations.json"
OUTPUT_MP4 = ROOT / "FINAL_DEMO_VIDEO.mp4"


def ffprobe_info(path: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def render_via_powerpoint_com(deck_path: Path, durations: dict, output_mp4: Path, padding_s: float = 0.5) -> None:
    import win32com.client  # type: ignore

    # CreateVideoStatus values: 0=None, 1=InProgress, 2=Queued, 3=Done, 4=Failed
    ppt = None
    pres = None
    temp_deck = output_mp4.parent / "_demo_deck_with_audio.pptx"
    if output_mp4.exists():
        output_mp4.unlink()

    try:
        ppt = win32com.client.Dispatch("PowerPoint.Application")
        try:
            ppt.Visible = 1
        except Exception:
            pass
        pres = ppt.Presentations.Open(str(deck_path.resolve()), WithWindow=False)

        slide_entries = {int(s["id"]): s for s in durations["slides"]}
        for idx, slide in enumerate(pres.Slides, start=1):
            entry = slide_entries.get(idx)
            if not entry:
                continue
            wav_path = (AUDIO_DIR / entry["file"]).resolve()
            dur = float(entry["duration_seconds"])
            if wav_path.exists():
                audio = slide.Shapes.AddMediaObject2(
                    FileName=str(wav_path),
                    LinkToFile=False,
                    SaveWithDocument=True,
                    Left=-100,
                    Top=-100,
                    Width=24,
                    Height=24,
                )
                try:
                    audio.AnimationSettings.PlaySettings.PlayOnEntry = True
                    audio.AnimationSettings.PlaySettings.HideWhileNotPlaying = True
                    audio.AnimationSettings.PlaySettings.PauseAnimation = False
                    audio.AnimationSettings.PlaySettings.StopAfterSlides = 1
                except Exception:
                    pass
                # Ensure audio starts automatically with slide transition
                try:
                    seq = slide.TimeLine.MainSequence
                    eff = seq.AddEffect(Shape=audio, effectId=83, trigger=2)  # msoAnimEffectMediaPlay, WithPrevious
                    eff.Timing.TriggerDelayTime = 0.0
                except Exception:
                    pass

            tr = slide.SlideShowTransition
            tr.AdvanceOnTime = True
            tr.AdvanceTime = round(dur + padding_s, 2)
            tr.AdvanceOnClick = False

        pres.SaveAs(str(temp_deck.resolve()))
        print(f"Exporting video via PowerPoint COM -> {output_mp4} ...")
        pres.CreateVideo(
            str(output_mp4.resolve()),
            UseTimingsAndNarrations=True,
            DefaultSlideDuration=5,
            VertResolution=1080,
            FramesPerSecond=30,
            Quality=85,
        )

        deadline = time.time() + 600
        while time.time() < deadline:
            status = int(pres.CreateVideoStatus)
            if status == 3:
                print("PowerPoint COM CreateVideo finished (status=3 Done).")
                break
            if status == 4:
                raise RuntimeError("PowerPoint CreateVideo returned status=4 (Failed).")
            print(f"  CreateVideoStatus={status} ... waiting", flush=True)
            time.sleep(3)
        else:
            raise TimeoutError("PowerPoint CreateVideo timed out after 600s.")

        pres.Close()
        pres = None
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        if ppt is not None:
            try:
                ppt.Quit()
            except Exception:
                pass
        if temp_deck.exists():
            try:
                temp_deck.unlink()
            except Exception:
                pass


def export_slides_png_com(deck_path: Path, out_dir: Path) -> list[Path]:
    import win32com.client  # type: ignore

    ppt = None
    pres = None
    pngs: list[Path] = []
    try:
        ppt = win32com.client.Dispatch("PowerPoint.Application")
        try:
            ppt.Visible = 1
        except Exception:
            pass
        pres = ppt.Presentations.Open(str(deck_path.resolve()), WithWindow=False)
        for idx, slide in enumerate(pres.Slides, start=1):
            p = out_dir / f"slide_{idx:02d}.png"
            slide.Export(str(p.resolve()), "PNG", 1920, 1080)
            pngs.append(p)
        pres.Close()
        pres = None
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        if ppt is not None:
            try:
                ppt.Quit()
            except Exception:
                pass
    return pngs


def render_via_ffmpeg_fallback(deck_path: Path, durations: dict, output_mp4: Path, padding_s: float = 0.5) -> None:
    print("Running ffmpeg fallback renderer (slide PNGs + fade + narration WAVs)...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        pngs = export_slides_png_com(deck_path, tmp_dir)
        seg_files: list[Path] = []
        slide_entries = {int(s["id"]): s for s in durations["slides"]}

        for idx, png in enumerate(pngs, start=1):
            entry = slide_entries[idx]
            wav = (AUDIO_DIR / entry["file"]).resolve()
            dur = float(entry["duration_seconds"]) + padding_s
            seg = tmp_dir / f"seg_{idx:02d}.mp4"
            fade_out_st = max(0.2, dur - 0.35)
            cmd = [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png),
                "-i",
                str(wav),
                "-filter_complex",
                f"[0:v]scale=1920:1080,fps=30,format=yuv420p,fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out_st:.2f}:d=0.35[v];"
                f"[1:a]apad=pad_dur={padding_s:.2f},atrim=0:{dur:.2f}[a]",
                "-map",
                "[v]",
                "-map",
                "[a]",
                "-t",
                f"{dur:.2f}",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                str(seg),
            ]
            subprocess.run(cmd, check=True)
            seg_files.append(seg)

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_files), encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(output_mp4),
            ],
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Render KavachWA FINAL_DEMO_VIDEO.mp4.")
    parser.add_argument("--deck", type=Path, default=DECK_PATH)
    parser.add_argument("--durations", type=Path, default=DURATIONS_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_MP4)
    parser.add_argument("--padding", type=float, default=0.5)
    parser.add_argument("--fallback", action="store_true", help="Skip COM CreateVideo and use ffmpeg fallback.")
    args = parser.parse_args()

    if not args.deck.exists():
        raise FileNotFoundError(f"Deck missing: {args.deck}")
    if not args.durations.exists():
        raise FileNotFoundError(f"Durations JSON missing: {args.durations}")

    durations = json.loads(args.durations.read_text(encoding="utf-8"))

    if args.fallback:
        render_via_ffmpeg_fallback(args.deck, durations, args.output, args.padding)
    else:
        try:
            render_via_powerpoint_com(args.deck, durations, args.output, args.padding)
        except Exception as exc:
            print(f"WARNING: PowerPoint COM export failed ({exc}). Switching to ffmpeg fallback.", file=sys.stderr)
            render_via_ffmpeg_fallback(args.deck, durations, args.output, args.padding)

    info = ffprobe_info(args.output)
    vstream = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    astream = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    dur = float(info["format"]["duration"])
    size_mb = int(info["format"]["size"]) / (1024 * 1024)
    print(f"VERIFIED VIDEO: {args.output}")
    print(f"  Duration : {dur:.2f}s ({int(dur//60)}m {dur%60:04.1f}s)")
    print(f"  Size     : {size_mb:.2f} MB")
    print(f"  Video    : {vstream.get('codec_name')} {vstream.get('width')}x{vstream.get('height')} @ {vstream.get('r_frame_rate')}" if vstream else "  Video    : MISSING")
    print(f"  Audio    : {astream.get('codec_name')} {astream.get('sample_rate')}Hz" if astream else "  Audio    : MISSING")
    if not vstream or not astream:
        return 1
    if dur >= 210:
        print(f"WARNING: duration {dur:.2f}s exceeds 210s (3m30s) target!", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
