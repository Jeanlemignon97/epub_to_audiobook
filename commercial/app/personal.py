"""Optional speech provider for personal loopback sessions only."""
import asyncio
import os
import re
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from .narration.progress import track_parts

VOICES = {
    "fr-FR-HenriNeural": "Henri",
    "fr-FR-DeniseNeural": "Denise",
    "en-US-GuyNeural": "Guy",
}


def enabled():
    return os.getenv("MODE", "local") == "local" and os.getenv("PERSONAL_EDGE") == "1"


def chunks(text):
    """Edge reads plain text. Make short headings audible and prefer paragraph breaks."""
    blocks = []
    size = 0
    for line in text.splitlines():
        if not (line := line.strip()):
            continue
        if not re.search(r"""[.!?,…:;—–]["'»”’)]*$""", line):
            line += "."
        # Reserve space for the double line break. Split exceptional long lines
        # at a word boundary if possible, never in the middle of a UTF-8 glyph.
        while len(line.encode()) > 3000:
            if blocks:
                yield "\n\n".join(blocks)
                blocks, size = [], 0
            prefix = line.encode()[:3000].decode("utf-8", "ignore")
            cut = max(prefix.rfind(". "), prefix.rfind("? "), prefix.rfind("! ")) + 1
            if cut < len(prefix) // 2:
                cut = max(0, prefix.rfind(" ")) or len(prefix)
            yield line[:cut]
            line = line[cut:].lstrip()
        length = len(line.encode())
        if blocks and size + length + 2 > 3000:
            yield "\n\n".join(blocks)
            blocks, size = [], 0
        size += length + (2 if blocks else 0)
        blocks.append(line)
    if blocks:
        yield "\n\n".join(blocks)


async def _request(text, provider_voice):
    import edge_tts

    speech = edge_tts.Communicate(text, provider_voice)
    data = bytearray()
    async for event in speech.stream():
        if event["type"] == "audio":
            data.extend(event["data"])
    if not data:
        raise RuntimeError("Aucun son reçu de Microsoft Edge.")
    return data


def synthesize(text, provider_voice, on_progress):
    if not enabled() or provider_voice not in VOICES:
        raise ValueError("Voix personnelle désactivée.")
    # Keep one seekable chapter, preserving the original MP3 frames.
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "parts.mp3"
        output = Path(work) / "chapter.mp3"
        with source.open("wb") as stream:
            for part in track_parts(chunks(text), on_progress):
                stream.write(asyncio.run(asyncio.wait_for(_request(part, provider_voice), 120)))
        subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(source),
             "-c:a", "copy", "-write_xing", "1", str(output)],
            check=True, capture_output=True, timeout=90,
        )
        return output.read_bytes()
