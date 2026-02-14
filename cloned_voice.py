#!/usr/bin/env python3
"""
Claude Voice Cloner

Arguments
- message: content of message to say
Files used:
- files/elevencreds.txt: API key for elevenlabs
"""
import argparse
import sys
from pathlib import Path

from elevenlabs.client import ElevenLabs
from elevenlabs.play import play


def load_api_key(creds_path: str = "files/elevencreds.txt") -> str:
    path = Path(creds_path)
    if not path.exists():
        print(f"Error: credentials file not found at {creds_path}", file=sys.stderr)
        sys.exit(1)
    return path.read_text().strip()


def get_or_create_voice(client: ElevenLabs, voice_name: str, voice_files: list[str]):
    voices = client.voices.get_all()
    matching = [v for v in voices.voices if v.name == voice_name]
    if matching:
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


def main():
    parser = argparse.ArgumentParser(description="Generate speech with a cloned voice")
    parser.add_argument("message", help="Text to speak")
    parser.add_argument("--file", nargs="+", default=["path/to/audio.mp3"], help="Audio file(s) to clone voice from")
    parser.add_argument("--name", default="Assistant Voice", help="Name for the cloned voice")
    parser.add_argument("--creds", default="files/elevencreds.txt", help="Path to API key file")
    args = parser.parse_args()

    client = ElevenLabs(api_key=load_api_key(args.creds))

    voice = get_or_create_voice(client, args.name, args.file)

    audio = client.text_to_speech.convert(
        text=args.message,
        voice_id=voice.voice_id,
        model_id="eleven_v3",
        output_format="mp3_44100_128",
    )

    play(audio)


if __name__ == "__main__":
    main()
