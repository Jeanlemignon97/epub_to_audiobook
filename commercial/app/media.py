"""Generate one seekable chapter from bounded, escaped speech requests."""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from xml.sax.saxutils import escape

import httpx
import imageio_ffmpeg

from . import personal
from .adapters import google_speech
from .adapters.audio_timing import pauses
from .adapters.audio_repair import splice
from .core.errors import Failure, LeaseLost
from .core.scripture import for_speech
from .narration.domain import AZURE, AZURE_IDS, WAVENET
from .narration.progress import Progress, track_parts
from .epub_reader import parse_epub

__all__ = ["parse_epub", "voices", "synthesize", "duration", "pauses", "splice", "validate_config"]

_MAC = sys.platform == "darwin"
_SYSTEM = {"local-fr": ("Thomas", "fr"), "local-en": ("Samantha", "en-us")}
_REGIONS = {"francecentral", "westeurope", "northeurope", "germanywestcentral"}


def validate_config():
    if os.getenv("MODE", "local") == "cloud":
        if os.getenv("AZURE_SPEECH_REGION", "francecentral") not in _REGIONS:
            raise RuntimeError("Région Speech européenne attendue.")
        google_speech.credentials(None)
    elif os.getenv("MODE", "local") != "local":
        raise RuntimeError("MODE invalide")
    elif google_speech.local_project():
        google_speech.credentials(google_speech.local_project())


def voices(*, trial: bool = False) -> list[dict]:
    if os.getenv("MODE", "local") == "local":
        rows = [("local-fr", "Français · système", "fr-FR"),
                ("local-en", "English · system", "en-US")]
        if google_speech.local_project():
            rows = [WAVENET[0]]
        elif personal.enabled():
            rows = [
                ("edge-" + name, label + " · Microsoft Edge", name[:5])
                for name, label in personal.VOICES.items()
            ] + rows
    else:
        rows = list(WAVENET)
        if os.getenv("AZURE_SPEECH_KEY", "").strip() and (trial or os.getenv("STRIPE_PRICE_AZURE")):
            rows.extend(AZURE)
        # Only the operator's short listening trial may use the premium voice.
        if trial:
            rows.append(("fr-FR-Chirp3-HD-Charon", "Google Chirp 3 HD · Charon", "fr-FR"))
    return [dict(id=voice, label=label, lang=lang, requires_azure=voice in AZURE_IDS)
            for voice, label, lang in rows]


def _chunks(text, say=False):
    # Bound SSML by UTF-8 bytes after escaping, with room for the XML envelope.
    chunk, size = [], 0
    ms = 0
    for line in text.splitlines():
        if not (line := line.strip()):
            continue
        if chunk:
            pause = f" [[slnc {ms}]] " if say else f' <break time="{ms}ms"/> '
            chunk.append(pause)
            size += len(pause)
        ms = 400 if line[-1] in ".?!…" else 650
        for word in re.findall(r"\S{1,600}\s{0,100}", line):
            word = word if say else escape(word)
            count = len(word.encode())
            if size + count > 4200 and chunk:
                yield "".join(chunk)
                chunk, size = [], 0
            chunk.append(word)
            size += count
        chunk.append(" ")
        size += 1
    if chunk:
        yield "".join(chunk)


def _local(chunk, voice, path):
    if _MAC:
        cmd = ["say", "-v", _SYSTEM[voice][0], "--file-format=WAVE", "--data-format=LEI16@24000", "-o", path]
    else:
        cmd = [shutil.which("espeak-ng") or "espeak", "-m", "-v", _SYSTEM[voice][1], "-w", path, "--stdin"]
    subprocess.run(cmd, input=chunk.encode(), check=True, capture_output=True, timeout=100)
    return path.read_bytes()


def _cloud(client, chunk, voice):
    if voice.endswith("Neural"):
        region = os.getenv("AZURE_SPEECH_REGION", "francecentral")
        if region not in _REGIONS:
            raise RuntimeError("Région Speech invalide.")
        xml = ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
               f'xml:lang="{voice[:5]}"><voice name="{voice}">{chunk}</voice></speak>')
        headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_SPEECH_KEY"],
                   "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
                   "Content-Type": "application/ssml+xml"}
        response = client.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                               headers=headers, content=xml.encode())
        return response.raise_for_status().content
    return google_speech.synthesize(client, chunk, voice)


def synthesize(text: str, voice: str, *, on_progress: Progress | None = None,
               trial: bool = False) -> bytes:
    if voice not in {v["id"] for v in voices(trial=trial)} or not text.strip() or len(text) > 60_000:
        raise ValueError("Texte ou voix invalide.")
    # Voice-specific pronunciation happens after the source length check and
    # before provider chunking. The displayed text and quota stay unchanged.
    text = for_speech(text, voice)
    if voice.startswith("edge-"):
        try:
            return personal.synthesize(text, voice.removeprefix("edge-"), on_progress)
        except LeaseLost:
            raise
        except Exception:
            raise Failure("provider", "Microsoft Edge est indisponible. Vérifiez Internet et réessayez.") from None
    local = voice in _SYSTEM
    if local:
        # Keep imported text from being interpreted as speech commands.
        text = text.translate(str.maketrans("[]", "()"))
    rate = 22050 if local and not _MAC else 24000
    with tempfile.TemporaryDirectory() as work, httpx.Client(timeout=90) as client:
        output = Path(work) / "chapter.mp3"
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "s16le",
               "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-ar", "24000",
               "-codec:a", "libmp3lame", "-b:a", "64k", str(output)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as encoder:
            for chunk in track_parts(_chunks(text, local and _MAC), on_progress):
                raw = (_local(chunk, voice, Path(work) / "part.wav") if local
                       else _cloud(client, chunk, voice))
                with wave.open(io.BytesIO(raw)) as audio:
                    if audio.getparams()[:3] != (1, 2, rate) or not audio.getnframes():
                        raise RuntimeError("Réponse audio invalide.")
                    encoder.stdin.write(audio.readframes(audio.getnframes()))
            encoder.stdin.close()
            if encoder.wait(timeout=120):
                raise RuntimeError("Échec du codage MP3.")
        return output.read_bytes()


def duration(mp3: bytes) -> float:
    # FFmpeg writes an Info frame with count, size, seek table and quality.
    # MPEG-2 Layer III uses 576 samples/frame at our 24 kHz sample rate.
    start = mp3.find(b"Info\x00\x00\x00\x0f", 0, 512)
    if start >= 0 and len(mp3) >= start + 144:
        frames = int.from_bytes(mp3[start + 8:start + 12])
        padding = int.from_bytes(mp3[start + 141:start + 144])
        samples = frames * 576 - (padding >> 12) - (padding & 4095)
        if samples > 0:
            return samples / 24000
    return len(mp3) / 8000  # Fallback for 64 kbit/s chapters without metadata.
