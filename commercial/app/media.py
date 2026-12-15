"""Generate one seekable chapter from bounded, escaped speech requests."""
import base64
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

import google.auth
import httpx
import imageio_ffmpeg
from google.auth.transport.requests import Request

from . import personal
from .epub_reader import parse_epub

__all__ = ["parse_epub", "voices", "synthesize", "duration", "validate_config"]
_MAC = sys.platform == "darwin"
_GOOGLE = "https://eu-texttospeech.googleapis.com/v1/text:synthesize"
_SYSTEM = {"local-fr": ("Thomas", "fr"), "local-en": ("Samantha", "en-us")}
_REGIONS = {"francecentral", "westeurope", "northeurope", "germanywestcentral"}


@lru_cache(maxsize=1)
def _credentials():
    return google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])[0]


def validate_config(*, trial: bool = False):
    if os.getenv("MODE", "local") == "cloud":
        if not trial and not os.getenv("AZURE_SPEECH_KEY", "").strip():
            raise RuntimeError("AZURE_SPEECH_KEY est nécessaire pour les voix incluses dans Essentiel.")
        if os.getenv("AZURE_SPEECH_REGION", "francecentral") not in _REGIONS:
            raise RuntimeError("Région Speech européenne attendue.")
        _credentials()
    elif os.getenv("MODE", "local") != "local":
        raise RuntimeError("MODE invalide")


def voices(*, trial: bool = False) -> list[dict]:
    if os.getenv("MODE", "local") == "local":
        rows = [("local-fr", "Français · système", "fr-FR"),
                ("local-en", "English · system", "en-US")]
        if personal.enabled():
            rows = [
                ("edge-" + name, label + " · Microsoft Edge", name[:5])
                for name, label in personal.VOICES.items()
            ] + rows
    else:
        rows = []
        if not trial or os.getenv("AZURE_SPEECH_KEY"):
            rows.extend([("fr-FR-HenriNeural", "Azure Henri", "fr-FR"),
                         ("fr-FR-DeniseNeural", "Azure Denise", "fr-FR"),
                         ("en-US-GuyNeural", "Azure Guy", "en-US"),
                         ("en-US-JennyNeural", "Azure Jenny", "en-US")])
        rows.extend([("fr-FR-Wavenet-G", "Google WaveNet G", "fr-FR"),
                     ("en-US-Wavenet-C", "Google WaveNet C", "en-US"),
                     ("en-US-Wavenet-D", "Google WaveNet D", "en-US")])
        # Only the operator's short listening trial may use the premium voice.
        if trial:
            rows.append(("fr-FR-Chirp3-HD-Charon", "Google Chirp 3 HD · Charon", "fr-FR"))
    return [dict(id=voice, label=label, lang=lang, requires_wave="-Wavenet-" in voice)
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
    headers = {}
    _credentials().before_request(Request(), "POST", _GOOGLE, headers)
    payload = {"input": {"ssml": f"<speak>{chunk}</speak>"},
               "voice": {"name": voice, "languageCode": voice[:5]},
               "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}}
    response = client.post(_GOOGLE, headers=headers, json=payload)
    return base64.b64decode(response.raise_for_status().json()["audioContent"], validate=True)


def synthesize(text: str, voice: str, *, before_chunk: Callable[[], None] | None = None,
               trial: bool = False) -> bytes:
    if voice not in {v["id"] for v in voices(trial=trial)} or not text.strip() or len(text) > 60_000:
        raise ValueError("Texte ou voix invalide.")
    if voice.startswith("edge-"):
        return personal.synthesize(text, voice.removeprefix("edge-"), before_chunk)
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
            for chunk in _chunks(text, local and _MAC):
                if before_chunk:
                    before_chunk()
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
