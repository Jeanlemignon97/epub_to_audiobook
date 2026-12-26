"""Lossy audio is decoded once. Splice mono PCM only at the selected silences."""
import math
import subprocess
import tempfile
from array import array
from pathlib import Path

import imageio_ffmpeg

# 24 kHz, signed 16-bit mono. Milliseconds map exactly to 48-byte frames.
_FRAME = 48
_RAW = ["-f", "s16le", "-ar", "24000", "-ac", "1"]


def _ffmpeg(*args):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
                    *args], check=True, capture_output=True, timeout=180)


def _decode(folder, audio):
    # Seekable input lets FFmpeg trim encoder padding at both ends.
    source, raw = folder / "in.mp3", folder / "decoded.pcm"
    source.write_bytes(audio)
    _ffmpeg("-i", source, "-vn", *_RAW, raw)
    return raw


def _encode(raw):
    target = raw.with_suffix(".mp3")
    _ffmpeg(*_RAW, "-i", raw, "-codec:a", "libmp3lame", "-b:a", "96k", target)
    return target.read_bytes()


def _level(samples):
    # Ignore silence. Avoid large gain changes on very short clips.
    power = count = 0
    for value in samples[::4]:
        if abs(value) > 160:
            power += value * value
            count += 1
    return math.sqrt(power / count) if count else 0


def _fit(pcm, original, cut):
    samples = array("h", pcm)
    first = next((i for i, x in enumerate(samples) if abs(x) > 160), None)
    if first is None:
        raise ValueError("Synthèse silencieuse")
    last = len(samples) - next(i for i, x in enumerate(reversed(samples)) if abs(x) > 160)
    if last - first < 4800:
        raise ValueError("Synthèse tronquée")
    a, b = max(0, first//24-15), min(len(pcm)//_FRAME, (last+23)//24+15)
    speech = samples[a*24:b*24]
    old = _level(array("h", original))
    new = _level(speech)
    if not old or not new:
        raise ValueError("Passage silencieux")
    gain = min(32000/max(map(abs, speech)), 1.4, max(.72, old / new))
    for i, value in enumerate(speech):
        speech[i] = round(value * gain * min(1, i / 120, (len(speech)-1-i) / 120))
    return (bytes(_FRAME * max(0, cut.lead-15)) + speech.tobytes() +
            bytes(_FRAME * max(0, cut.tail-15)))


def _copy(source, dest, length):
    while length:
        chunk = source.read(min(length, 1024**2))
        if not chunk:
            raise ValueError("Piste incomplète")
        dest.write(chunk)
        length -= len(chunk)


def splice(original, edits):
    """Return full audio, matched before/after reels and the time mapping."""
    spans = []
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        source = _decode(folder, original).rename(folder / "original.pcm")
        full, before, after = (folder / (name + ".pcm") for name in ("full", "before", "after"))
        size = source.stat().st_size
        with source.open("rb") as src, full.open("wb") as out, before.open("wb") as old, after.open("wb") as new:
            for cut, replacement in edits:
                left, right = cut.left * _FRAME, min(size, cut.right * _FRAME)
                if not src.tell() <= left < right or cut.right * _FRAME - size > _FRAME:
                    raise ValueError("Coupe hors de la piste")
                _copy(src, out, left - src.tell())
                segment = src.read(right - left)
                pcm = _decode(folder, replacement).read_bytes()
                fixed = _fit(pcm, segment, cut)
                at = out.tell() // _FRAME
                out.write(fixed)
                spans.append([cut.left, cut.right, at, out.tell() // _FRAME])
                old.write(segment + bytes(180 * _FRAME))
                new.write(fixed + bytes(180 * _FRAME))
            _copy(src, out, size - src.tell())
        return _encode(full), _encode(before), _encode(after), spans
