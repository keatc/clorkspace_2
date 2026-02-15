#!/usr/bin/env python3
"""
TTS using ElevenLabs API with cloned voice support.
Creates audio files based on provided text using a cloned voice.

Arguments:
text

Files:
files/elevencreds.txt: API key for elevenlabs
"""

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from elevenlabs.client import ElevenLabs
from elevenlabs.play import play


def load_api_key(creds_path: str = "files/elevencreds.txt") -> str:
    path = Path(creds_path)
    if not path.exists():
        print(f"Error: credentials file not found at {creds_path}", file=sys.stderr)
        sys.exit(1)
    return path.read_text().strip()


def parse_speed_prefix(text: str) -> tuple[float, str]:
    match = re.match(r"^\[(\d+\.?\d*)\]\s*", text)
    if match:
        return float(match.group(1)), text[match.end():]
    return 1.15, text


def get_or_create_voice(client: ElevenLabs, voice_name: str, voice_files: list[str]):
    voices = client.voices.get_all()
    matching = [v for v in voices.voices if v.name == voice_name]
    if matching:
        # Delete all but the most recent duplicate
        for old in matching[1:]:
            client.voices.delete(old.voice_id)
            print(f"Deleted old voice: {old.voice_id}")
        return matching[0]
    voice = client.voices.ivc.create(
        name=voice_name,
        files=[open(f, "rb") for f in voice_files],
    )
    print(f"Created new cloned voice: {voice.voice_id}")
    return voice


def text_to_speech(text: str, client: ElevenLabs, voice_id: str = None, voice_files: list[str] = None, voice_name: str = None, output_path: str = "output.mp3") -> str:
    speed, text = parse_speed_prefix(text)

    if not voice_id:
        voice = get_or_create_voice(client, voice_name, voice_files)
        voice_id = voice.voice_id

    t0 = time.time()
    audio = client.text_to_speech.convert(
        text=text,
        voice_id=voice_id,
        model_id="eleven_flash_v2_5", # eleven_v3, eleven_flash_v2_5, eleven_flash_v2
        output_format="mp3_44100_128",
        voice_settings={
            "stability": 0.0,
            "similarity_boost": 0.5,
            "style": 0.3,
            "speed": speed,
        },
    )

    audio_bytes = b"".join(audio)
    print(f"[ElevenLabs TTS API: {time.time() - t0:.2f}s]")
    Path(output_path).write_bytes(audio_bytes)
    print(f"Audio saved to {output_path}")
    return output_path


MAX_AUDIO_FILES = 10


def cleanup_old_audio(output_dir: Path):
    mp3_files = sorted(output_dir.glob("*.mp3"), key=lambda f: f.stat().st_mtime)
    while len(mp3_files) > MAX_AUDIO_FILES:
        oldest = mp3_files.pop(0)
        oldest.unlink()
        print(f"Deleted old audio: {oldest}")


def main():
    parser = argparse.ArgumentParser(description="Generate TTS audio using ElevenLabs cloned voice")
    parser.add_argument("text", help="Text to convert to speech")
    parser.add_argument("--voice-id", default=None, help="Use a premade voice ID directly (skips cloning)")
    parser.add_argument("--file", nargs="+", default=["apprentice.mp3"], help="Audio file(s) to clone voice from")
    parser.add_argument("--name", default="Assistant Voice", help="Name for the cloned voice")
    default_output = datetime.now().strftime("%Y%m%d_%H%M%S") + ".mp3"
    parser.add_argument("--output", "-o", default=default_output, help="Output file path")
    parser.add_argument("--creds", default="files/elevencreds.txt", help="Path to API key file")
    parser.add_argument("--no-play", action="store_true", help="Skip auto-playing the audio")
    args = parser.parse_args()

    client = ElevenLabs(api_key=load_api_key(args.creds))
    output = text_to_speech(args.text, client, voice_id=args.voice_id, voice_files=args.file, voice_name=args.name, output_path=args.output)
    cleanup_old_audio(Path(output).parent)
    if not args.no_play:
        play(open(output, "rb").read())


if __name__ == "__main__":
    main()