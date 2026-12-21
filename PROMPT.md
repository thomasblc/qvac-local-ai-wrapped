# The prompt to share

Paste this into your coding agent (Claude Code, Codex, Gemini CLI, OpenCode, or one running on a local model):

```text
Make my Local AI Wrapped 2026: read https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/AGENT.md and follow it step by step.
```

Your agent runs one script and only sees which cards have data. Your numbers go straight into the
animation on your screen.

No agent? Run it yourself:

```bash
mkdir -p local-ai-wrapped && cd local-ai-wrapped &&\
  curl -fsSL --create-dirs -o wrapped.py https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/wrapped.py -o template/wrapped.html https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/template/wrapped.html -o schema/wrapped.schema.json https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/schema/wrapped.schema.json
python3 wrapped.py all --open --show
```
