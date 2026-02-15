#!/usr/bin/env python3
"""
Claude Chat Agent (SDK version)
Script that returns a response from Claude using the Anthropic Python SDK.
Messages are sent with curated chat history of recent user and assistant messages.

Arguments
- message: content of message to send
- role: role for message to take in chat. "user" or "assistant" (defaults to "user").
Files used:
- claude_credentials.txt for API-key/credential info
- messages.txt to store curated chat history
- system.txt to store the system prompt
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

from anthropic import Anthropic

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(SCRIPT_DIR, "files", "claude_credentials.txt")
MESSAGES_FILE = os.path.join(SCRIPT_DIR, "files", "messages.txt")
SYSTEM_FILE = os.path.join(SCRIPT_DIR, "files", "system.txt")

MODEL = "claude-haiku-4-5-20251001"
MAX_MESSAGES = 25


def load_api_key():
    """Load the API key from claude_credentials.txt."""
    with open(CREDENTIALS_FILE, "r") as f:
        return f.read().strip()


def load_system_prompt():
    """Load the system prompt from system.txt, if it exists."""
    if not os.path.exists(SYSTEM_FILE):
        return None
    with open(SYSTEM_FILE, "r") as f:
        return f.read().strip() or None


def load_messages():
    """Load chat history from messages.txt."""
    if not os.path.exists(MESSAGES_FILE):
        return []
    with open(MESSAGES_FILE, "r") as f:
        content = f.read().strip()
    if not content:
        return []
    return json.loads(content)


def save_messages(messages):
    """Save chat history to messages.txt, keeping only the last MAX_MESSAGES."""
    messages = messages[-MAX_MESSAGES:]
    with open(MESSAGES_FILE, "w") as f:
        json.dump(messages, f, indent=2)


def send_message(client, system_prompt, messages):
    """Send messages to the Claude API and return the assistant's response text."""
    kwargs = {
        "model": MODEL,
        "max_tokens": 1024,
        "messages": messages,
    }
    if system_prompt:
        kwargs["system"] = system_prompt

    message = client.messages.create(**kwargs)
    return message.content[0].text


def main():
    parser = argparse.ArgumentParser(description="Chat with Claude via the Anthropic SDK.")
    parser.add_argument("message", help="Content of the message to send.")
    parser.add_argument(
        "--role",
        choices=["user", "assistant"],
        default="user",
        help='Role for the message (default: "user").',
    )
    parser.add_argument(
        "--speak",
        action="store_true",
        help="Play the response as speech using 11_tts.py.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip wake word check.",
    )
    args = parser.parse_args()

    messages = load_messages()

    # Always append the new message to history
    messages.append({"role": args.role, "content": args.message})
    save_messages(messages)

    # Only call the Claude API if triggered by wake word or force
    should_respond = args.force or "charlie" in args.message.lower()
    if not should_respond or args.role != "user":
        return

    client = Anthropic(api_key=load_api_key())
    system_prompt = load_system_prompt()

    t0 = time.time()
    response_text = send_message(client, system_prompt, messages)
    print(f"[Claude API: {time.time() - t0:.2f}s]")
    print(response_text)
    messages.append({"role": "assistant", "content": response_text})
    save_messages(messages)

    # Handle [read FILENAME] responses — read the file and send contents back
    while True:
        match = re.match(r"^\[read\s+(.+?)\]", response_text)
        if not match:
            break
        filename = match.group(1)
        filepath = os.path.join(SCRIPT_DIR, filename)
        try:
            with open(filepath, "r") as f:
                file_contents = f.read()
            print(f"[Reading file: {filepath}]")
        except FileNotFoundError:
            file_contents = f"Error: file '{filename}' not found."
            print(file_contents)
        messages.append({"role": "user", "content": file_contents})
        save_messages(messages)
        t0 = time.time()
        response_text = send_message(client, system_prompt, messages)
        print(f"[Claude API: {time.time() - t0:.2f}s]")
        print(response_text)
        messages.append({"role": "assistant", "content": response_text})
        save_messages(messages)

    if args.speak:
        elevenlabs_script = os.path.join(SCRIPT_DIR, "11_tts.py")
        t0 = time.time()
        subprocess.run([sys.executable, elevenlabs_script, response_text, "--voice-id", "MClEFoImJXBTgLwdLI5n"])
        print(f"[TTS: {time.time() - t0:.2f}s]")


if __name__ == "__main__":
    main()
