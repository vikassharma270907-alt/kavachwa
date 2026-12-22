"""Local Hindi speech recognition. Only 'fixtures' sends fixed public scripts to gTTS."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import wave
from tempfile import TemporaryDirectory


def transcribe(path: str | Path) -> str:
    from faster_whisper import WhisperModel  # pyright: ignore[reportMissingImports]
    import numpy as np  # pyright: ignore[reportMissingImports]
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, 16000, 2):
            raise ValueError("Expected mono 16 kHz signed 16-bit PCM WAV")
        if not 0 < wav.getnframes() <= 16000 * 60:
            raise ValueError("Expected 1–60 seconds of speech")
        audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
    model = WhisperModel(os.getenv("KAVACH_ASR", "tiny"), device="cpu",
                         compute_type="int8", local_files_only=True)
    segments, _ = model.transcribe(audio, language="hi", beam_size=5,
                                   condition_on_previous_text=False, temperature=0)
    return " ".join(s.text.strip() for s in segments).strip()


def fixtures():
    from gtts import gTTS  # pyright: ignore[reportMissingImports]
    phrases = {
        "voice-sample.wav": "मेरे पार्सल पर डिलीवरी अटेम्प्टेड दिखा रहा है, पर कोई नहीं आया। अब क्या करूँ?",
        "voice-reply.wav": "सिर्फ़ स्कैन से विज़िट कन्फर्म नहीं होती। आपकी कम्प्लेंट डिलीवरी रिव्यू के लिए दर्ज हो गई है।",
    }
    with TemporaryDirectory() as folder:
        mp3 = Path(folder) / "voice.mp3"
        for filename, phrase in phrases.items():
            gTTS(phrase, lang="hi", timeout=15).save(str(mp3))
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp3),
                            "-ar", "16000", "-ac", "1", filename], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("fixtures")
    commands.add_parser("transcribe").add_argument("path")
    args = parser.parse_args()
    if args.mode == "fixtures":
        fixtures()
    else:
        sys.stdout.buffer.write((transcribe(args.path) + "\n").encode("utf-8"))
