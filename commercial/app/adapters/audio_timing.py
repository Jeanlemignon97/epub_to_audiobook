"""Measure the MP3 offline. Only silence intervals leave this adapter."""
import re
import subprocess

import imageio_ffmpeg


def pauses(data: bytes) -> list[tuple[int, int]]:
    if not data.startswith((b"ID3", b"\xff")):
        return []
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostats", "-f", "mp3",
            "-i", "pipe:0", "-af", "silencedetect=n=-43dB:d=0.14", "-f", "null", "-"]
    result = subprocess.run(args, input=data, capture_output=True, timeout=90, check=True)
    matches = re.findall(rb"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", result.stderr)
    return [(round(float(end) * 1000), round(float(width) * 1000)) for end, width in matches]
