"""Generate anonymous samples. No network use without an explicit opt-in."""
import argparse
import json
import os
import secrets
from pathlib import Path

from . import media

SAMPLE = """La dernière barque

À dix-huit heures trente, Éloïse traversa le pont de pierre.
« Tu entends ce bruit, Gabriel ? »
Il tendit l’oreille. Sur la rivière, une rame effleurait l’eau.

Un instant de silence

Puis le vieux passeur leur fit signe de monter."""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paid", action="store_true")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if not args.paid:
        print(SAMPLE)
        print("Aucun appel. Utilisez --paid pour générer les quatre voix facturées.")
        return
    if os.getenv("MODE") != "cloud" or not os.getenv("AZURE_SPEECH_KEY"):
        parser.error("MODE=cloud et les deux fournisseurs sont requis.")
    media.validate_config()
    voices = [v["id"] for v in media.voices() if v["lang"] == "fr-FR"]
    secrets.SystemRandom().shuffle(voices)
    args.folder.mkdir(mode=0o700)
    mapping = dict(zip("ABCD", voices, strict=True))
    (args.folder / "resultats.json").write_text(json.dumps(mapping))
    for label, voice in mapping.items():
        (args.folder / f"{label}.mp3").write_bytes(media.synthesize(SAMPLE, voice))


if __name__ == "__main__":
    main()
