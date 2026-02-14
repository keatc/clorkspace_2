#!/usr/bin/env python3
"""
Speech to Text using ElevenLabs Realtime API 
Streams microphone audio over WebSocket for low-latency transcription.
Inputs final text to claude_chat.py..

Files:
files/elevencreds.txt: API key for elevenlabs
files/transcripts/YYYY-MM-DD.txt: daily transcript logs
"""

import argparse
import array
import base64
import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

import pyaudio
import websockets.sync.client as ws_client

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_FRAMES = 1024
FORMAT = pyaudio.paInt16


TRANSCRIPTS_DIR = os.path.join(SCRIPT_DIR, "files", "transcripts")


def save_transcript(text: str):
    os.makedirs(TRANSCRIPTS_DIR, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    filepath = os.path.join(TRANSCRIPTS_DIR, f"{today}.txt")
    timestamp = datetime.now().strftime("%H:%M:%S")
    with open(filepath, "a") as f:
        f.write(f"[{timestamp}] {text}\n")


def load_api_key(creds_path: str = "files/elevencreds.txt") -> str:
    path = Path(creds_path)
    if not path.exists():
        print(f"Error: credentials file not found at {creds_path}", file=sys.stderr)
        sys.exit(1)
    return path.read_text().strip()


FOLLOWUP_WINDOW = 8.0
INTERRUPT_RMS = 3000  # mic volume threshold to interrupt playback (overwritten by calibration)
CALIBRATION_MULTIPLIER = 1.5  # interrupt threshold = peak speaker bleed * this


def calibrate_interrupt_threshold(mp3_path: str) -> float:
    """Play an mp3 through speakers and measure mic pickup to set INTERRUPT_RMS."""
    print(f"Calibrating interrupt threshold using {mp3_path}...")
    pa = pyaudio.PyAudio()
    stream = pa.open(
        format=FORMAT,
        channels=CHANNELS,
        rate=SAMPLE_RATE,
        input=True,
        frames_per_buffer=CHUNK_FRAMES,
    )

    # Start playing the mp3
    player = subprocess.Popen(["afplay", mp3_path])
    rms_values = []

    # Record mic levels while audio plays
    while player.poll() is None:
        data = stream.read(CHUNK_FRAMES, exception_on_overflow=False)
        rms = audio_rms(data)
        rms_values.append(rms)

    stream.stop_stream()
    stream.close()
    pa.terminate()

    if not rms_values:
        print("Calibration failed: no audio recorded. Using default.")
        return INTERRUPT_RMS

    peak_rms = max(rms_values)
    avg_rms = sum(rms_values) / len(rms_values)
    threshold = peak_rms * CALIBRATION_MULTIPLIER
    print(f"Calibration: avg={avg_rms:.0f}, peak={peak_rms:.0f}, threshold={threshold:.0f}")
    return threshold

last_response_time = 0.0


def send_to_claude_chat(text: str, mute_event: threading.Event, interrupt_event: threading.Event, force: bool = False):
    global last_response_time
    chat_script = os.path.join(SCRIPT_DIR, "claude_chat.py")
    if not os.path.exists(chat_script):
        print(f"Warning: {chat_script} not found, skipping chat input.", file=sys.stderr)
        return
    mute_event.set()
    interrupt_event.clear()
    cmd = [sys.executable, chat_script, text, "--speak"]
    if force:
        cmd.append("--force")
    proc = subprocess.Popen(cmd, start_new_session=True)
    while proc.poll() is None:
        if interrupt_event.is_set():
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait()
            print("\n[Interrupted by user]")
            break
        time.sleep(0.05)
    mute_event.clear()
    last_response_time = time.time()


def in_followup_window() -> bool:
    return (time.time() - last_response_time) <= FOLLOWUP_WINDOW


def audio_rms(data: bytes) -> float:
    """Calculate RMS volume of 16-bit PCM audio."""
    samples = array.array("h", data)
    if not samples:
        return 0.0
    return (sum(s * s for s in samples) / len(samples)) ** 0.5


def stream_microphone(ws, stop_event: threading.Event, mute_event: threading.Event, interrupt_event: threading.Event):
    """Capture mic audio and send chunks over the WebSocket."""
    silence = b"\x00" * (CHUNK_FRAMES * 2)
    pa = pyaudio.PyAudio()
    stream = pa.open(
        format=FORMAT,
        channels=CHANNELS,
        rate=SAMPLE_RATE,
        input=True,
        frames_per_buffer=CHUNK_FRAMES,
    )
    try:
        mute_started = None
        baseline_rms = 0.0
        baseline_samples = []
        while not stop_event.is_set():
            data = stream.read(CHUNK_FRAMES, exception_on_overflow=False)
            if mute_event.is_set():
                rms = audio_rms(data)
                if mute_started is None:
                    mute_started = time.time()
                    baseline_samples = []
                    baseline_rms = 0.0
                elapsed = time.time() - mute_started
                if elapsed < 1.0:
                    # First second: measure speaker bleed baseline
                    baseline_samples.append(rms)
                else:
                    if baseline_samples and baseline_rms == 0.0:
                        baseline_rms = sum(baseline_samples) / len(baseline_samples)
                    # Interrupt if voice is significantly above speaker baseline
                    if rms > baseline_rms + INTERRUPT_RMS:
                        interrupt_event.set()
                chunk = silence
            else:
                mute_started = None
                chunk = data
            msg = json.dumps({
                "message_type": "input_audio_chunk",
                "audio_base_64": base64.b64encode(chunk).decode("ascii"),
            })
            try:
                ws.send(msg)
            except Exception:
                break
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()


def main():
    parser = argparse.ArgumentParser(description="Realtime speech-to-text using ElevenLabs API")
    parser.add_argument("--creds", default="files/elevencreds.txt", help="Path to API key file")
    parser.add_argument("--no-chat", action="store_true", help="Skip sending text to claude_chat.py")
    parser.add_argument("--language", default=None, help="ISO 639-1 language code (e.g. 'en')")
    args = parser.parse_args()

    global INTERRUPT_RMS
    INTERRUPT_RMS = calibrate_interrupt_threshold(os.path.join(SCRIPT_DIR, "files", "baseline.mp3"))

    api_key = load_api_key(args.creds)

    params = f"model_id=scribe_v2_realtime&audio_format=pcm_{SAMPLE_RATE}&commit_strategy=vad"
    if args.language:
        params += f"&language_code={args.language}"
    url = f"wss://api.elevenlabs.io/v1/speech-to-text/realtime?{params}"

    committed_texts = []
    stop_event = threading.Event()
    mute_event = threading.Event()
    interrupt_event = threading.Event()

    print("Connecting to ElevenLabs realtime STT...")
    with ws_client.connect(url, additional_headers={"xi-api-key": api_key}) as ws:
        print("Connected. Speak now (Ctrl+C to stop).\n")

        mic_thread = threading.Thread(target=stream_microphone, args=(ws, stop_event, mute_event, interrupt_event), daemon=True)
        mic_thread.start()

        try:
            while True:
                raw = ws.recv()
                msg = json.loads(raw)
                msg_type = msg.get("message_type")

                if msg_type == "partial_transcript":
                    text = msg.get("text", "")
                    if text:
                        print(f"\r  ... {text}", end="", flush=True)

                elif msg_type in ("committed_transcript", "committed_transcript_with_timestamps"):
                    text = msg.get("text", "")
                    if text:
                        print(f"\033[2K\r> {text}")
                        committed_texts.append(text)
                        save_transcript(text)
                        if "charlie fireball" in text.lower():
                            webbrowser.open("https://www.youtube.com/watch?v=HMqgVXSvwGo")
                        if "i love you" in text.lower():
                            send_to_claude_chat('say "You have a girlfriend, bro."', mute_event, interrupt_event, force=True)
                        if "shot" in text.lower() and any(w in text.lower() for w in ["should", "shall"]):
                            answer = random.choice(["yes", "no"])
                            print(f'say "hell {answer} brother!"')
                            send_to_claude_chat(f'say "hell {answer} brother!"', mute_event, interrupt_event, force=True)
                        if not args.no_chat:
                            followup = in_followup_window()
                            send_to_claude_chat(text, mute_event, interrupt_event, force=followup)

                elif msg_type == "session_started":
                    pass

                elif msg_type.endswith("_error") or msg_type in ("quota_exceeded", "rate_limited"):
                    print(f"\nError: {msg}", file=sys.stderr)
                    break

        except KeyboardInterrupt:
            print("\n\nStopping...")
        finally:
            stop_event.set()
            mic_thread.join(timeout=2)

    full_text = " ".join(committed_texts).strip()
    if full_text:
        print(f"\nFull transcription: {full_text}")
    else:
        print("\nNo speech detected.")


if __name__ == "__main__":
    main()
