"""
speak.py - persona voices with fake-but-convincing emotion, using Kokoro TTS.

Runs fully offline on the CPU. Put these two files next to this script:
    kokoro-v1.0.onnx
    voices-v1.0.bin

USAGE (PowerShell, from this folder):
    python speak.py moon "Hello there!"
    python speak.py anubis "[menacing] You should not have come here."
    python speak.py moon "[excited] You came back! [teasing] I knew you would."
    python speak.py moon --demo              # hear every emotion of a persona
    python speak.py --voices                 # list every voice Kokoro offers
    python speak.py moon "Hi" --save hi.wav  # also save the audio to a file

HOW EMOTION WORKS
Kokoro has no emotion control, so each emotion is a preset (voice, speed, and
optionally a blend of two voices). The AI writes a tag at the start of a
sentence, like "[teasing] Oh, it's you again!". The tag is stripped before
speaking and picks the preset. A tag sticks until the next tag. A missing or
unknown tag falls back to the persona's default emotion.

HOW TO ADD ANOTHER ENGINE LATER (e.g. Fish Speech)
1. Write a class like KokoroEngine with a synthesize() method.
2. Register it in ENGINES.
3. Add a "fish": {...} entry to each emotion preset.
4. Change ENGINE_NAME. Nothing else needs to change.
"""

import argparse
import os
import re
import sys

import numpy as np

# ============================================================
# SETTINGS - this is the part you will tweak by ear
# ============================================================

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_FILE = os.path.join(HERE, "kokoro-v1.0.onnx")
VOICES_FILE = os.path.join(HERE, "voices-v1.0.bin")

ENGINE_NAME = "kokoro"  # which engine in ENGINES (below) is active

# Each emotion preset holds one settings block per engine.
# "voice" is either a voice name ("bm_george") or a blend {"af_bella": 0.6, "af_nicole": 0.4}.
# "speed" must be between 0.5 and 2.0 (1.0 = normal).
# "pause" is the silence (seconds) between sentences for that persona.
PERSONAS = {
    "moon": {
        "default_emotion": "happy",
        "default_line": "Well hello there! What are we getting into today?",
        "pause": 0.15,
        "emotions": {
            "happy":   {"kokoro": {"voice": "af_bella", "speed": 1.10, "lang": "en-us"}},
            "excited": {"kokoro": {"voice": "af_bella", "speed": 1.25, "lang": "en-us"}},
            "teasing": {"kokoro": {"voice": {"af_bella": 0.6, "af_nicole": 0.4}, "speed": 1.05, "lang": "en-us"}},
            "shy":     {"kokoro": {"voice": {"af_bella": 0.5, "af_nicole": 0.5}, "speed": 0.92, "lang": "en-us"}},
            "annoyed": {"kokoro": {"voice": "af_bella", "speed": 0.98, "lang": "en-us"}},
        },
    },
    "anubis": {
        "default_emotion": "calm",
        "default_line": "Good evening. I have been expecting you.",
        "pause": 0.35,
        "emotions": {
            "calm":       {"kokoro": {"voice": "bm_george", "speed": 1, "lang": "en-gb"}},
            "menacing":   {"kokoro": {"voice": "bm_george", "speed": 0.90, "lang": "en-gb"}},
            "amused":     {"kokoro": {"voice": "bm_george", "speed": 0.96, "lang": "en-gb"}},
            "displeased": {"kokoro": {"voice": {"bm_george": 0.6, "bm_lewis": 0.4}, "speed": 0.85, "lang": "en-gb"}},
        },
    },
}


# ============================================================
# TEXT CLEANING AND SENTENCE PLANNING
# ============================================================
# The AI's reply may contain markdown, emoji and roleplay actions.
# A voice would read all of that out loud, so we remove it first.
# The [emotion] tags are deliberately left alone here.

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")  # [text](url) -> text
_URL = re.compile(r"https?://\S+")
_BOLD = re.compile(r"(\*\*|__)(.+?)\1", re.DOTALL)  # **bold** -> bold
_ACTION = re.compile(r"\*[^*\n]+\*")  # *giggles* -> removed completely
_LINE_START = re.compile(r"^\s*(#{1,6}\s+|[-*+]\s+|>\s+|\d+\.\s+)", re.MULTILINE)
_EMOJI = re.compile(
    "["
    "\U0001F1E6-\U0001F1FF"  # flags
    "\U0001F300-\U0001FAFF"  # symbols, faces, objects
    "\U0001F000-\U0001F2FF"
    "\u2600-\u27BF"          # misc symbols, dingbats
    "\u2B00-\u2BFF"
    "\uFE0F\u200D"           # emoji glue characters
    "\u200B-\u200F\u2060-\u2064\uFEFF"  # invisible characters
    "]+"
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?\u2026])\s+|\n+")  # split after . ! ? ... or at newlines
_LEADING_TAG = re.compile(r"^\s*\[([A-Za-z_ -]{1,24})\]\s*")
_STRAY_TAG = re.compile(r"\[[A-Za-z_ -]{1,24}\]")


def clean_text(text):
    """Remove everything a voice should not read out loud (keeps [emotion] tags)."""
    text = _CODE_BLOCK.sub(" ", text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _BOLD.sub(r"\2", text)      # bold first: keep the words
    text = _ACTION.sub(" ", text)      # then delete *actions* entirely
    text = _LINE_START.sub("", text)
    text = text.replace("*", "").replace("~", "").replace("\u2026", "...")
    text = _EMOJI.sub("", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def plan(persona, text):
    """Turn raw text into a list of (emotion, sentence), one entry per sentence."""
    p = PERSONAS[persona]
    default = p["default_emotion"]
    current = default
    steps = []
    for raw in _SENTENCE_SPLIT.split(clean_text(text)):
        raw = raw.strip()
        if not raw:
            continue
        match = _LEADING_TAG.match(raw)
        if match:
            tag = match.group(1).strip().lower()
            current = tag if tag in p["emotions"] else default  # unknown tag -> default
            raw = raw[match.end():]
        raw = re.sub(r"\s{2,}", " ", _STRAY_TAG.sub("", raw)).strip()  # drop tags in the middle of a sentence
        if not re.search(r"[A-Za-z0-9]", raw):  # nothing speakable (e.g. just "...")
            continue
        steps.append((current, raw))
    return steps


# ============================================================
# ENGINES - everything engine-specific lives here
# ============================================================

class TTSEngine:
    """The interface every engine implements. The rest of the script only uses this."""

    name = "base"

    def synthesize(self, persona, emotion, sentence):
        """Return (samples, sample_rate) for ONE sentence."""
        raise NotImplementedError

    def list_voices(self):
        return []


class KokoroEngine(TTSEngine):
    name = "kokoro"

    def __init__(self):
        # Imported here so a future engine does not need kokoro-onnx installed.
        from kokoro_onnx import Kokoro

        for path in (MODEL_FILE, VOICES_FILE):
            if not os.path.isfile(path):
                raise FileNotFoundError(
                    f"Missing {os.path.basename(path)}. It must be in the same folder as speak.py ({HERE})."
                )
        self.kokoro = Kokoro(MODEL_FILE, VOICES_FILE)  # slow part: a few seconds, once per run
        self._blends = {}

    def _voice(self, spec):
        """A plain name is used as-is. A dict is blended into one new voice."""
        if isinstance(spec, str):
            return spec
        key = tuple(sorted(spec.items()))
        if key not in self._blends:
            total = sum(spec.values())
            mix = sum(w * self.kokoro.get_voice_style(name) for name, w in spec.items())
            self._blends[key] = (mix / total).astype(np.float32)
        return self._blends[key]

    def synthesize(self, persona, emotion, sentence):
        preset = PERSONAS[persona]["emotions"][emotion].get(self.name)
        if preset is None:
            raise KeyError(f"{persona}/{emotion} has no '{self.name}' settings")
        samples, sample_rate = self.kokoro.create(
            sentence,
            voice=self._voice(preset["voice"]),
            speed=preset["speed"],
            lang=preset["lang"],
        )
        return samples, sample_rate

    def list_voices(self):
        return sorted(self.kokoro.get_voices())


ENGINES = {"kokoro": KokoroEngine}
_engines = {}


def get_engine(name=None):
    """Create the engine once, then reuse it (loading the model is the slow part)."""
    name = name or ENGINE_NAME
    if name not in _engines:
        _engines[name] = ENGINES[name]()
    return _engines[name]


# ============================================================
# SPEAKING
# ============================================================

def _play(samples, sample_rate):
    import sounddevice as sd  # imported here so --save works even without audio output

    sd.play(samples, sample_rate)
    sd.wait()  # without this the script would exit before you hear anything


def speak(persona, text=None, on_event=None, save_to=None, play=True):
    """
    Speak text as a persona. This is the function a UI or voice loop will call.

    on_event, if given, is called with small dicts:
        {"type": "state", "value": "thinking" | "speaking" | "idle"}
        {"type": "emotion", "value": "teasing"}
        {"type": "sentence", "text": "..."}
    Returns (samples, sample_rate) of the whole message.
    """
    persona = persona.lower()
    if persona not in PERSONAS:
        raise ValueError(f"Unknown persona '{persona}'. Choose from: {', '.join(PERSONAS)}")
    p = PERSONAS[persona]

    def emit(event):
        if on_event:
            try:
                on_event(event)
            except Exception as err:  # a broken UI must never stop the voice
                print(f"(event handler error: {err})", file=sys.stderr)

    if not text or not text.strip():
        text = p["default_line"]
    steps = plan(persona, text)
    if not steps:
        raise ValueError("Nothing to say after cleaning the text.")

    engine = get_engine()
    emit({"type": "state", "value": "thinking"})
    try:
        # 1) Generate every sentence with its own emotion preset.
        sample_rate = None
        chunks = []
        for index, (emotion, sentence) in enumerate(steps):
            samples, rate = engine.synthesize(persona, emotion, sentence)
            if sample_rate is None:
                sample_rate = rate  # always trust the engine's own rate
            elif rate != sample_rate:
                raise RuntimeError("The engine changed sample rate mid-message.")
            samples = np.asarray(samples, dtype=np.float32)
            if index < len(steps) - 1:  # silence only BETWEEN sentences
                gap = np.zeros(int(p["pause"] * sample_rate), dtype=np.float32)
                samples = np.concatenate([samples, gap])
            chunks.append(samples)
        full = np.concatenate(chunks)

        if save_to:
            import soundfile as sf

            sf.write(save_to, full, sample_rate)

        # 2) Play one sentence at a time so UI events match what you hear.
        if play:
            emit({"type": "state", "value": "speaking"})
            for (emotion, sentence), chunk in zip(steps, chunks):
                emit({"type": "emotion", "value": emotion})
                emit({"type": "sentence", "text": sentence})
                _play(chunk, sample_rate)
        return full, sample_rate
    finally:
        emit({"type": "state", "value": "idle"})


# ============================================================
# COMMAND LINE (a thin wrapper around speak())
# ============================================================

def main():
    try:
        sys.stdout.reconfigure(errors="replace")  # stops Windows consoles crashing on odd characters
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Speak text as a persona with Kokoro TTS.")
    parser.add_argument("persona", nargs="?", help="one of: " + ", ".join(PERSONAS))
    parser.add_argument("text", nargs="*", help="what to say (optional; tags like [teasing] allowed)")
    parser.add_argument("--save", metavar="FILE.wav", help="also save the audio to a file")
    parser.add_argument("--demo", action="store_true", help="speak a line in every emotion of the persona")
    parser.add_argument("--voices", action="store_true", help="list all voices the engine offers")
    args = parser.parse_args()

    if args.voices:
        print("\n".join(get_engine().list_voices()))
        return
    if not args.persona or args.persona.lower() not in PERSONAS:
        parser.error("choose a persona: " + ", ".join(PERSONAS))

    persona = args.persona.lower()
    text = " ".join(args.text)
    if args.demo:
        text = " ".join(f"[{e}] This is my {e} voice." for e in PERSONAS[persona]["emotions"])

    state = {"emotion": ""}

    def show(event):  # prints what is being spoken, handy while tuning
        if event["type"] == "emotion":
            state["emotion"] = event["value"]
        elif event["type"] == "sentence":
            print(f"[{state['emotion']}] {event['text']}")

    try:
        speak(persona, text, on_event=show, save_to=args.save)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()