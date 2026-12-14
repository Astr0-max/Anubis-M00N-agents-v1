"""
talk.py - type to an OpenCode persona and hear it answer out loud.

Put this file in the same folder as speak.py (it imports it).

USAGE (PowerShell, from this folder):
    python talk.py anubis            # chat with Anubis
    python talk.py moon              # chat with Moon
    python talk.py moon --silent     # print replies only (handy for debugging)
    python talk.py moon --raw        # also show exactly what OpenCode printed

HOW IT WORKS
    your text -> `opencode run --agent <name> "<text>"` -> reply text
              -> speak.speak() cleans it, reads the [emotion] tags, and talks.
Each persona maps to an OpenCode agent by name (see AGENTS below). Check the real
names with:  opencode agent list

Later, the typed input() line is the only part that gets replaced by a microphone.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

import speak  # our voice script (must be in the same folder)

# ============================================================
# SETTINGS
# ============================================================

# persona name -> OpenCode agent name. Edit these to match `opencode agent list`.
AGENTS = {"anubis": "anubis", "moon": "M00N"}

WORKDIR = os.path.dirname(os.path.abspath(__file__))  # folder OpenCode runs in
TIMEOUT_SECONDS = 180  # give up on a reply after this long

# Adds a one-line reminder to every message so a small model keeps answers short
# and uses emotion tags. Turn off if the agent's own prompt already does this.
VOICE_REMINDER = True

# After running with --raw you may see decoration lines OpenCode prints around the
# answer (headers, tool activity). List what those lines START with, and they will
# not be spoken. Example: IGNORE_LINE_PREFIXES = ("> ", "| ")
IGNORE_LINE_PREFIXES = ()

_ANSI = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")  # terminal colour codes


# ============================================================
# TALKING TO OPENCODE
# ============================================================

def find_opencode():
    exe = os.environ.get("OPENCODE_BIN") or shutil.which("opencode")
    if not exe:
        raise FileNotFoundError(
            "Could not find 'opencode'. Check that `opencode --version` works in this "
            "PowerShell, or set the OPENCODE_BIN environment variable to its full path."
        )
    return exe


def build_message(persona, text):
    """One line only: newlines in an argument can break on Windows."""
    text = " ".join(text.split())
    if VOICE_REMINDER:
        tags = ", ".join(f"[{e}]" for e in speak.PERSONAS[persona]["emotions"])
        text += (
            f" (Voice reply: 1 to 3 short spoken sentences, no markdown, no emoji, no code."
            f" Begin with one emotion tag from {tags} and add a new tag whenever the feeling changes.)"
        )
    return text


def ask_opencode(persona, text, continue_session):
    """Run one non-interactive OpenCode turn and return its raw output."""
    exe = find_opencode()
    message = build_message(persona, text)
    if exe.lower().endswith((".cmd", ".bat")):
        # npm installs a .cmd shim on Windows; cmd.exe treats these characters specially.
        message = re.sub(r"[&|<>^%]", " ", message)

    cmd = [exe, "run", "--agent", AGENTS[persona]]
    if continue_session:
        cmd.append("--continue")  # keep the conversation going
    cmd.append(message)

    env = dict(os.environ, NO_COLOR="1")  # ask for plain text, no colours
    result = subprocess.run(
        cmd,
        cwd=WORKDIR,
        env=env,
        stdin=subprocess.DEVNULL,  # never sit waiting for keyboard input
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TIMEOUT_SECONDS,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "unknown error").strip()[:600])
    return result.stdout


def clean_reply(raw_output):
    """Strip colour codes and any decoration lines you listed in IGNORE_LINE_PREFIXES."""
    text = _ANSI.sub("", raw_output)
    lines = [
        line for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(IGNORE_LINE_PREFIXES)
    ]
    return "\n".join(lines).strip()


# ============================================================
# THE CHAT LOOP
# ============================================================

def chat(persona, silent, show_raw):
    state = {"emotion": ""}

    def show(event):  # prints what is being spoken, with its emotion
        if event["type"] == "emotion":
            state["emotion"] = event["value"]
        elif event["type"] == "sentence":
            print(f"  [{state['emotion']}] {event['text']}")

    if not silent:
        print("Loading the voice (a few seconds)...")
        speak.get_engine()  # load Kokoro now so the first reply isn't delayed

    print(f"Talking to {persona}. Type a message, or 'quit' to exit.\n")
    has_session = False  # becomes True after the first successful reply
    while True:
        try:
            user_text = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_text:
            continue
        if user_text.lower() in ("quit", "exit", "q"):
            break

        try:
            raw_output = ask_opencode(persona, user_text, continue_session=has_session)
        except subprocess.TimeoutExpired:
            print(f"(No reply after {TIMEOUT_SECONDS}s. It may be waiting for a permission or stuck.)")
            continue
        except (FileNotFoundError, RuntimeError) as err:
            print(f"(OpenCode problem: {err})")
            continue

        if show_raw:
            print("--- RAW OPENCODE OUTPUT ---")
            print(repr(raw_output))
            print("--- END RAW ---")

        reply = clean_reply(raw_output)
        if not reply:
            print("(OpenCode returned an empty reply.)")
            continue
        has_session = True

        try:
            speak.speak(persona, reply, on_event=show, play=not silent)
        except ValueError as err:  # nothing speakable left after cleaning
            print(f"(Nothing to say: {err})")
            print(reply)
        if silent:
            print(f"{persona}> {reply}")


def main():
    try:
        sys.stdout.reconfigure(errors="replace")  # stops Windows consoles crashing on odd characters
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Chat with an OpenCode persona out loud.")
    parser.add_argument("persona", choices=list(AGENTS), help="who to talk to")
    parser.add_argument("--silent", action="store_true", help="print replies, do not speak")
    parser.add_argument("--raw", action="store_true", help="show OpenCode's raw output (for debugging)")
    args = parser.parse_args()

    try:
        chat(args.persona, args.silent, args.raw)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
