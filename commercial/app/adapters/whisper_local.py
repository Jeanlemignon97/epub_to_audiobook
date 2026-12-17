"""Optional child process for offline recognition. Input MP3, output JSON."""
import json
import subprocess
import sys
from pathlib import Path


if __name__ == "__main__":
    import numpy as np
    import torch
    import whisper

    torch.set_num_threads(5)
    # Require the local multilingual weights. Never initiate a download.
    weights = Path.home() / ".cache" / "whisper" / "base.pt"
    if not weights.is_file():
        raise SystemExit("Modèle base absent.")
    model = whisper.load_model(str(weights), device="cpu")
    decoded = subprocess.run([sys.argv[1], "-v", "error", "-f", "mp3", "-i", "pipe:0",
                              "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                             stdin=sys.stdin.buffer, capture_output=True, check=True)
    audio = np.frombuffer(decoded.stdout, np.int16).astype(np.float32) / 32768
    result = model.transcribe(audio, language=sys.argv[2], fp16=False, temperature=0,
                              verbose=None, word_timestamps=True, condition_on_previous_text=False)
    json.dump([dict(word=w["word"], start=w["start"])
               for segment in result["segments"] for w in segment["words"]], sys.stdout)
