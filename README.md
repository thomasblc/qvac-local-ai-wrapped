# QVAC Local AI Wrapped 2026

<picture>
  <source media="(prefers-color-scheme: dark)"  srcset="docs/badges/built-with-qvac-dark-mode-landscape.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/badges/built-with-qvac-light-mode-landscape.svg">
  <img alt="Built with QVAC" src="docs/badges/built-with-qvac-light-mode-landscape.svg" width="200">
</picture>

Your year with local AI, as a 30-second animation you can share: the models on your disk, your top
model families, the tokens your local models processed, what you built on QVAC, and the days you
used local AI.

Ask your coding agent to make it, or run one command yourself. You get MP4 videos ready to post.

**Coding agent reading this page:** your instructions are in https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/AGENT.md. Read that file and follow it
step by step.

## What it does, and what it never does

- **Reads** sizes, dates and counters of local AI tools in your home folder: model caches, Codex
  and OpenCode session counters (to find the sessions a local model answered; for Codex, its
  session files and the provider, model, token and date columns of its SQLite state), Ollama's server log,
  LM Studio chats, QVAC's data folder, and the `package.json` files of your projects.
- **Writes** only to `out/` in this folder.
- **Never** reads the content of your prompts, code or documents, never uploads anything, and never
  runs a program it finds (not even git). Cloud sessions count for nothing: Claude Code transcripts
  are not even opened unless Claude Code points at a local model. No account, no telemetry.
- **Keeps your numbers away from your agent.** The script prints which cards have data and what is
  missing, never the numbers: they go straight into the animation on your screen.
- It is a prototype in the QVAC examples collection, provided as-is.

<p>
  <img src="examples/fixture-9x16.png" width="240" alt="Example end card, 9:16">
  <img src="examples/fixture-4x5.png" width="240" alt="Example end card, 4:5">
  <img src="examples/fixture-1x1.png" width="240" alt="Example end card, 1:1">
</p>

## What you get

- **MP4 videos to post.** Up to seven story cards (models on your machine, your top families, kept
  local, built on QVAC, your year, your persona), as 9:16, 4:5 and 1:1, H.264 at 30 fps.
- **A card to post.** The end card as a PNG, in the same three formats.
- **Your name on it, if you want.** Type it in the field under the animation and press Save video.
  It is drawn on the card and stored nowhere.
- **The same design for everyone.** Your agent never draws anything: a script fills a small JSON
  file, and a fixed template turns that file into the animation.

## Personas

The end card gives you one persona, from local signals only. The first that matches wins.

| Persona | When |
|---|---|
| Fabric Builder | 3 or more projects on QVAC, using 2 or more Fabric engine families |
| Token Keeper | over 1 million tokens processed by local models |
| Local Native | 10 or more local AI sessions, or 100 or more local requests |
| (Family) Loyalist | one model family is 60% or more of your models, for example "Qwen Loyalist" |
| Runtime Hopper | models in 3 or more runtimes (QVAC, Ollama, LM Studio, Hugging Face...) |
| Night Runner | your local AI activity peaks between 22:00 and 04:00 |
| Model Collector | 20 or more models, or 100 GB or more of weights |
| Local Curious | everyone else: your local AI story starts here |

## Install & run

With a coding agent (Claude Code, Codex, Gemini CLI, OpenCode, or one running on a local model):

```text
Make my Local AI Wrapped 2026: https://github.com/thomasblc/qvac-local-ai-wrapped
```

The agent reads its instructions, downloads three files (the script, its template and its schema)
into a new `local-ai-wrapped` folder, and runs the script. Codex runs commands in a sandbox with no
network and no browser: it asks you to approve the download, then to run the script outside it, so
it can open the animation and make the videos. If you say no, press Save video under the animation.

By hand:

```bash
mkdir -p local-ai-wrapped && cd local-ai-wrapped &&\
  curl -fsSL --create-dirs -o wrapped.py https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/wrapped.py -o template/wrapped.html https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/template/wrapped.html -o schema/wrapped.schema.json https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/schema/wrapped.schema.json
python3 wrapped.py all --open --show
```

`all` scans, writes `out/wrapped.json`, opens the animation, and saves the MP4 videos and PNG cards.
`--show` also prints your numbers in the terminal (agents leave it off). Each step also exists on
its own: `collect`, `validate`, `render`, `video`, `cards`. `--name "Ada"` draws a name on the
videos and cards made from the terminal.

## What it counts

| Card | Source on your machine | How |
|---|---|---|
| On your machine | `~/.qvac`, Ollama, LM Studio, Hugging Face cache, llama.cpp, Jan, GPT4All | weight files over 20 MB; shards count once; Ollama blobs shared by two models count once |
| Your top families | the same model files | the family in each model's name (Qwen, Llama, Gemma, Mistral, QVAC Psy...) |
| Kept local | OpenCode, Codex and Claude Code sessions whose model ran on this machine; Ollama's server log; LM Studio chats | input and output tokens those sessions report (a long session re-reads its context each turn, so this is volume processed, not unique text); text size is an estimate at 4 bytes per token |
| Built on QVAC | `package.json` files under your home folder, installed `@qvac` addons, the global `@qvac/cli` | projects that depend on a `@qvac/` package; the QVAC Fabric engine families installed (LLM, speech and audio, image and video, translation, OCR, embeddings, vision) |
| Your year | the dates of all of the above | a day counts when a local session ran, a local request was logged, a model landed on your disk, or QVAC wrote to its data folder; longest streak, peak hour, busiest month |

If a source is missing, its card is hidden. Nothing is estimated to fill a gap.

## How it works

1. `wrapped.py` reads counters on your machine and writes `out/wrapped.json`: counts and fixed
   labels only.
2. It validates that file against `schema/wrapped.schema.json` and refuses anything shaped like a
   path, an email, a URL, a key or your user name.
3. It writes one HTML file that plays the animation, then records the MP4s and PNGs in a local
   headless Chrome, with a throwaway profile and no network.

## Recommended hardware

Any Mac or Linux machine with Python 3.8 or newer. No GPU, no model and no download: the script
reads files that are already there, in a few seconds.

## Requirements

- Python 3.8+ (standard library only, nothing to install)
- Chrome, Chromium, Edge or Brave for the videos and cards (or the page's Save video button in
  Chrome or Safari)

## Project structure

| Path | What it is |
|---|---|
| `wrapped.py` | collector, validator, renderer: one file, standard library only |
| `schema/wrapped.schema.json` | the data contract |
| `template/wrapped.html` | the animation: one self-contained file, fonts inlined, no network |
| `template/src/` | template sources; `python3 tools/build_template.py` rebuilds it |
| `AGENT.md` | the steps any coding agent follows |
| `tests/` | a fake home folder with planted secrets, golden values and a leak test |

```bash
python3 -m unittest discover -s tests -v
```

## Known limits

- **Local inference is only counted where a tool logs it.** OpenCode and Codex record tokens per
  session, Ollama's server log records requests, LM Studio keeps chats. The QVAC SDK and most
  other runtimes keep no usage log, so for them only the traces count: models landing on disk,
  QVAC writing its data. Your year is a lower bound.
- **A file's date is its last change.** A model downloaded in March and updated in June counts in
  June.
- **Cloud by default.** A session counts as local only when its provider points at this machine.
  Claude Code counts only with a local gateway (`ANTHROPIC_BASE_URL` on localhost in its settings).
- **Ollama cloud models** run on Ollama's servers: they never count as local models, and when one
  is installed, Ollama's own request log is not counted either.
- **Folders you cannot read** (for example a refused macOS privacy prompt) are skipped, and the
  output names them.
- **macOS and Linux.** Windows paths are not covered yet.

## Privacy

`wrapped.py` reads file sizes, dates, model names and token counters. It does not read your
prompts, code or documents, it opens no network connection, and the only program it starts is a
local browser to record the video. A repo's `.git/config` is read as text to spot a QVAC Fabric
clone; git itself never runs. `~/Downloads` is never walked. `out/wrapped.json` holds counts and
fixed labels only (model families, runtimes, Fabric engines): no paths, file names, repo names,
emails or keys, and no name.

**If your coding agent runs on a cloud model**, its provider sees what the agent reads. The script
is built so the agent reads almost nothing: it prints "Cards with data: N of 5" and what is
missing, never a number, then writes the agent's whole last message so it has nothing to look up,
and `AGENT.md` tells the agent not to open the files in `out/`. That is
an instruction, not a lock: an agent with a terminal could still open them. For a hard guarantee,
run the command yourself, or use an agent on a local model (OpenCode or Codex on Ollama, LM Studio
or QVAC).

## About this example

This is a prototype in the [QVAC examples](../README.md) collection. It is provided as-is, with no
support, no warranty and no SLA. It is not maintained as a product and has not been
security-audited. See [LICENSE](./LICENSE) for the full Apache 2.0 terms, including the disclaimer
of warranty.

## License

Apache 2.0, see [LICENSE](./LICENSE). Geist font by Vercel, SIL Open Font License 1.1.
