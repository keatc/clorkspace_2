#!/usr/bin/env python3
"""
Text-to-speech
Creates audio files based on provided text using ElevenLabs cloned voice.

Arguments:
text

Files:
files/elevencreds.txt: API key for elevenlabs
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
    parser = argparse.ArgumentParser(description="Generate speech audio from text using ElevenLabs cloned voice.")
    parser.add_argument("text", help="Text to convert to speech.")
    parser.add_argument(
        "-o", "--output",
        default="output.mp3",
        help="Output audio file path (default: output.mp3)",
    )
    parser.add_argument(
        "--file", nargs="+", default=["apprentice.mp3"],
        help="Audio file(s) to clone voice from",
    )
    parser.add_argument(
        "--name", default="Assistant Voice",
        help="Name for the cloned voice",
    )
    parser.add_argument(
        "--creds", default="files/elevencreds.txt",
        help="Path to API key file",
    )
    parser.add_argument(
        "-p", "--play",
        action="store_true",
        help="Play the audio file after generation.",
    )
    args = parser.parse_args()

    client = ElevenLabs(api_key=load_api_key(args.creds))

    voice = get_or_create_voice(client, args.name, args.file)

    audio = client.text_to_speech.convert(
        text=args.text,
        voice_id=voice.voice_id,
        model_id="eleven_v3",
        output_format="mp3_44100_128",
    )

    audio_bytes = b"".join(audio)
    Path(args.output).write_bytes(audio_bytes)
    print(f"Audio saved to: {args.output}")

    if args.play:
        play(open(args.output, "rb").read())


if __name__ == "__main__":
    main()
