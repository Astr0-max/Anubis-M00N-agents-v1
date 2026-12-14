# Anubis & M00N Agent Setup

This repo contains the agent configuration for **Anubis** and **M00N** — two OpenCode agents with distinct personalities, shared PC capabilities, and optional voice/RAG features for a home setup.

---

## Repository Structure

| Path | Purpose |
|---|---|
| `.opencode/agents/anubis.md`, `.opencode/agents/moon.md` | **Core agent personas** — model-agnostic, used everywhere |
| `AGENTS.md` | **Shared PC capability rules** — launch/kill apps, media keys, shell access |
| `voice-rules.md` | **Voice-specific rules** (emotion tags, sentence limits) — home only |
| `memory/home-memory.md` | **Personal memory template** — loaded via OpenCode config on home setup |
| `.opencode.json` | **Minimal OpenCode config** — references `AGENTS.md` + `home-memory.md`; provider/model set at runtime |
| `home/` | **Home-only extras** (gitignored bulky files live here) |
| `home/Voices/` | Kokoro TTS scripts (`speak.py`, `talk.py`, `speak_server.py`) |
| `home/rag/` | RAG MCP server (`rag_server.py`) |
| `plugins/kokoro-voice.js` | TTS plugin for OpenCode (home only) |

---

## Use on the College PC (No Voice, No Local Models)

**No Python installs, no model downloads, no keys in the repo.**

1. **Install OpenCode:**
   ```bash
   npm install -g opencode-ai
   ```

2. **Clone this repo anywhere:**
   ```bash
   git clone https://github.com/Astr0-max/Anubis-M00N-agents-v1.git
   cd Anubis-M00N-agents-v1
   ```

3. **Run OpenCode in the repo folder:**
   ```bash
   opencode
   ```
   - OpenCode will pick up `.opencode/agents/` automatically (agents `anubis` and `moon`).
   - `.opencode.json` loads `AGENTS.md` as shared instructions.
   - **Log in to your own provider** when prompted (Anthropic, OpenAI, Google, etc.). No API keys are stored in this repo.
   - Select any model your provider offers — agents are model-agnostic.

4. **Use it:**
   ```bash
   opencode run --agent anubis "what's my CPU usage?"
   opencode run --agent moon "open youtube"
   ```

**That's it.** The college PC gets the agents + PC capabilities. Voice, RAG, and local models stay at home.

---

## Home Setup (Full Restore — Voice + Local LLM + RAG)

### Prerequisites
- OpenCode CLI: `npm install -g opencode-ai`
- Python 3.10+
- LM Studio running OpenAI-compatible server on **port 1234**

### 1. Copy config to OpenCode directory
```powershell
# Windows
Copy-Item .opencode\agents\* $env:USERPROFILE\.config\opencode\agents\
Copy-Item AGENTS.md, voice-rules.md, memory\home-memory.md $env:USERPROFILE\.config\opencode\
Copy-Item plugins\kokoro-voice.js $env:USERPROFILE\.config\opencode\plugins\
```

### 2. Create OpenCode config (`%USERPROFILE%\.config\opencode\opencode.json`)
```json
{
  "$schema": "https://opencode.ai",
  "provider": {
    "lmstudio": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "LM Studio",
      "options": { "baseURL": "http://127.0.0.1:1234/v1" },
      "models": {
        "Anubis General": { "name": "Anubis General" },
        "qwen/qwen3.5-9b": { "name": "Qwen 3.5 9B" }
      }
    }
  },
  "model": "lmstudio/Anubis General",
  "plugin": ["file:///C:/Users/YOURNAME/.config/opencode/plugins/kokoro-voice.js"],
  "mcp": {
    "anubis-rag": {
      "command": ["python", "C:\\Users\\YOURNAME\\path\\to\\home\\rag\\rag_server.py"],
      "type": "local"
    }
  },
  "instructions": ["AGENTS.md", "voice-rules.md", "memory/home-memory.md"]
}
```
- Fix `YOURNAME` and paths to match your machine.
- Load your model in LM Studio; server on **1234**.

### 3. Voice models (download manually — gitignored)
From `hexgrad/kokoro` on Hugging Face, place beside `home/Voices/speak.py`:
- `kokoro-v1.0.onnx`
- `voices-v1.0.bin`

Run voice server: `python home/Voices/speak_server.py` (port 7891).

### 4. RAG memory
```bash
python home/rag/rag_server.py
```
Creates LanceDB on first run.

### 5. Test
```
opencode run --agent anubis "hello"
python home/Voices/talk.py
```

---

## Notes
- **No secrets in git.** `.opencode.json` has no provider creds — you log in at runtime. `service.json` is excluded.
- **No model weights.** `*.onnx`, `*.bin`, `*.gguf` are gitignored.
- **Memory file** (`memory/home-memory.md`) is a template — fill in locally, then `.gitignore` it if you add real data.
- The `agents/` folder at repo root is **deprecated** — use `.opencode/agents/`.