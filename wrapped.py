#!/usr/bin/env python3
"""Local AI Wrapped 2026.

One file, Python standard library only, no network. Reads sizes, dates and
counters of local AI tools on this machine, writes aggregates to
out/wrapped.json, validates them, and renders the fixed template. Nothing
leaves the machine, and no number is printed unless you pass --show: an agent
that runs this script relays which cards have data, never the data.

    python3 wrapped.py all [--open]       everything below in one go (what agents run)
    python3 wrapped.py collect [--show]   scan this machine, write out/wrapped.json
    python3 wrapped.py validate           check out/wrapped.json against the schema
    python3 wrapped.py render [--open]    write out/local-ai-wrapped-2026.html
    python3 wrapped.py video              MP4 videos (9:16, 4:5, 1:1) with a local Chrome
    python3 wrapped.py cards              PNG end cards with a local Chrome

Supports Python 3.8+. Tested on macOS and Linux.
"""

import argparse
import base64
import datetime as dt
import json
import os
import re
import math
import select
import shutil
import socket
import stat
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = "2.0.0"
SCHEMA_ID = "local-ai-wrapped/2"
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
SCHEMA_PATH = ROOT / "schema" / "wrapped.schema.json"
TEMPLATE_PATH = ROOT / "template" / "wrapped.html"

GB = 1024 ** 3
MIN_WEIGHTS_BYTES = 20 * 1024 ** 2  # files under 20 MB are tokenizers, configs, not models
BYTES_PER_TOKEN = 4  # documented approximation for English text and code

LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]")
LOCAL_PROVIDER_IDS = {"ollama", "lmstudio", "lm-studio", "llama.cpp", "llamacpp", "llama-cpp",
                      "qvac", "oss", "local", "mlx", "jan", "vllm-local"}

# ---------------------------------------------------------------------------
# Fixed vocabularies. Only these strings can reach wrapped.json.
# ---------------------------------------------------------------------------

FAMILIES = [  # (display name, regex on a lowercased file or model name)
    ("QVAC Psy", r"(med|bot|translate|transcribe|vision)psy"),
    ("Qwen", r"qwen|qwq"),
    ("Llama", r"llama|codellama"),
    ("Gemma", r"gemma"),
    ("Mistral", r"mistral|mixtral|ministral|devstral|magistral|codestral"),
    ("DeepSeek", r"deepseek"),
    ("GPT-OSS", r"gpt-oss|gpt_oss|gptoss"),
    ("Phi", r"(^|[^a-z])phi-?\d"),
    ("Granite", r"granite"),
    ("SmolLM", r"smollm"),
    ("Nemotron", r"nemotron"),
    ("GLM", r"(^|[^a-z])glm"),
    ("Kimi", r"kimi"),
    ("MiniMax", r"minimax"),
    ("OLMo", r"olmo"),
    ("Whisper", r"whisper"),
    ("Parakeet", r"parakeet"),
    ("FLUX", r"flux"),
    ("Stable Diffusion", r"stable-diffusion|sdxl|sd3|sd-?1\.5|sd_xl|sdxs"),
    ("Wan", r"(^|[^a-z])wan[-_ ]?2"),
    ("LTX", r"(^|[^a-z])ltx"),
    ("Bergamot", r"bergamot"),
    ("Kokoro", r"kokoro"),
    ("Supertonic", r"supertonic"),
    ("Embeddings", r"embed|bge-|(^|[^a-z])e5-|gte-|minilm|nomic"),
]
FAMILY_NAMES = [f for f, _ in FAMILIES]
_FAMILY_RX = [(f, re.compile(rx)) for f, rx in FAMILIES]

LOYALIST_FAMILIES = [f for f in FAMILY_NAMES if f != "Embeddings"]  # "Embeddings Loyalist" is not a fan

RUNTIMES = ["QVAC", "Ollama", "LM Studio", "Hugging Face", "llama.cpp", "Jan", "GPT4All"]
TOOLS = ["opencode", "codex", "claude-code", "ollama", "lm-studio"]  # where local inference is logged

# Installed @qvac addons -> the QVAC Fabric engine family they run on.
QVAC_ENGINES = {
    "fabric": "LLM", "llm-llamacpp": "LLM",
    "asr-ggml": "Speech and audio", "tts-ggml": "Speech and audio", "audiogen-ggml": "Speech and audio",
    "decoder-audio": "Speech and audio", "bci-whispercpp": "Speech and audio",
    "diffusion-cpp": "Image and video",
    "translation-nmtcpp": "Translation",
    "ocr-ggml": "OCR",
    "embed-llamacpp": "Embeddings", "turbovec-ggml": "Embeddings",
    "classification-ggml": "Vision", "vla-ggml": "Vision",
}
ENGINE_NAMES = ["LLM", "Speech and audio", "Image and video", "Translation", "OCR", "Embeddings", "Vision"]
PLATFORM_RX = re.compile(r"-(darwin|linux|win32|android|ios)(-[a-z0-9_]+)*$")

SOURCES = ["models:qvac", "models:ollama", "models:lmstudio", "models:llama.cpp", "models:jan",
           "models:gpt4all", "models:huggingface", "inference:opencode", "inference:codex",
           "inference:claude-code", "inference:ollama-log", "inference:lmstudio-chats",
           "qvac:projects", "qvac:engines", "qvac:cli", "activity:qvac"]

PERSONAS = ["fabric-builder", "token-keeper", "local-native", "family-loyalist", "runtime-hopper",
            "night-runner", "model-collector", "local-curious"]  # in the order they are tried

TOTAL_CARDS = 5  # models, top families, kept local, built on QVAC, your year

# Folders never walked when looking for QVAC projects.
SKIP_DIRS = {"Library", "Applications", "Pictures", "Music", "Movies", "Public",
             "target", "build", "dist", "anaconda3", "miniconda3", "miniforge3", "Android", "Downloads",
             "node_modules", "Pods", "DerivedData", "venv", ".venv",
             "site-packages", "go", "snap"}


def log(msg):
    sys.stderr.write(msg + "\n")


SCAN = {"real_home": True, "ollama_cloud": False, "denied": set(), "truncated": False}


def _isdir(p):
    """os.path.isdir never raises: Path.is_dir re-raises permission errors on Python 3.8 to 3.12."""
    try:
        return os.path.isdir(p)
    except (OSError, ValueError):
        return False


def _read_regular(p, limit):
    """Bytes of a regular file (symlinks followed), at most `limit`. None for FIFOs, devices,
    directories, unreadable or bigger files. Never blocks and never reads without a bound."""
    try:
        st = os.stat(str(p))
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            return None
        fd = os.open(str(p), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except (OSError, ValueError):
        return None
    try:
        with os.fdopen(fd, "rb") as fh:
            data = fh.read(limit + 1)
    except OSError:
        return None
    return data if len(data) <= limit else None


def _read_json(p, limit=1024 * 1024):
    data = _read_regular(p, limit)
    if data is None:
        return None
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None


def _open_lines(p, limit=1024 ** 3):
    """A text stream over a regular file, or None (FIFOs and devices would block or never end)."""
    try:
        st = os.stat(str(p))
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            return None
        fd = os.open(str(p), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        return os.fdopen(fd, "r", errors="replace")
    except (OSError, ValueError):
        return None


def _int(x):
    try:
        return max(0, int(x or 0))
    except (TypeError, ValueError):
        return 0


def _is_cloud_model(name):
    """Ollama cloud models (gpt-oss:120b-cloud, kimi-k2:1t-cloud) run on Ollama's servers."""
    n = str(name or "").lower()
    return n.endswith("-cloud") or n.endswith(":cloud") or ":cloud" in n or "-cloud:" in n


def env_path(name, default):
    """A folder the user moved with an environment variable. Ignored when scanning another
    folder with --home: the variables describe this machine's real home, not that folder."""
    v = os.environ.get(name)
    return Path(v) if (v and SCAN["real_home"]) else Path(default)


def family_of(name):
    low = name.lower()
    for fam, rx in _FAMILY_RX:
        if rx.search(low):
            return fam
    return None


def is_local_url(url):
    if not url:
        return False
    m = re.match(r"^[a-z]+://(\[[^\]]+\]|[^/:]+)", str(url).strip().lower())
    return bool(m) and m.group(1) in LOCAL_HOSTS


class Year:
    def __init__(self, year, today):
        self.year = year
        self.start = dt.date(year, 1, 1)
        self.end = min(dt.date(year, 12, 31), today)
        self.start_ts = time.mktime(self.start.timetuple())
        self.end_ts = time.mktime((self.end + dt.timedelta(days=1)).timetuple())

    def has(self, d):
        return self.start <= d <= self.end

    def has_ts(self, ts):
        return self.start_ts <= ts < self.end_ts


class Activity:
    """Days and hours with local AI: a local session, a logged local request, a model landing on
    disk, QVAC writing its data. Each (day, hour) counts once, so a folder of 400 files written in
    one session is one hour of activity, not 400. Only aggregates leave this object."""

    def __init__(self, yr):
        self.yr = yr
        self.slots = set()

    def add_ts(self, ts):
        if not self.yr.has_ts(ts):
            return
        t = dt.datetime.fromtimestamp(ts)
        self.slots.add((t.date(), t.hour))

    def add_day_hour(self, d, hour):
        if self.yr.has(d) and 0 <= hour <= 23:
            self.slots.add((d, hour))

    def days(self):
        return {d for d, _ in self.slots}

    def hours(self):
        h = [0] * 24
        for _, hr in self.slots:
            h[hr] += 1
        return h

    def add_iso(self, iso):
        try:
            t = dt.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            return
        self.add_ts(t.timestamp())


# ---------------------------------------------------------------------------
# Local models on disk
# ---------------------------------------------------------------------------

WEIGHT_EXT = (".gguf", ".safetensors", ".bin", ".onnx", ".pt", ".pth", ".ckpt", ".mlpackage",
              ".mlmodelc", ".tflite", ".npz", ".ggml")
SHARD_RX = re.compile(r"-\d{5}-of-\d{5}")


def _walk_weights(base, max_depth=6):
    """Yield (folder relative to base, name, size, file identity, mtime) for weight files or bundles."""
    base = str(base)
    if not _isdir(base):
        return
    base_depth = len(Path(base).parts)
    for root, dirs, files in os.walk(base, followlinks=False):
        depth = len(Path(root).parts) - base_depth
        rel = os.path.relpath(root, base)
        bundles = [d for d in dirs if d.endswith((".mlmodelc", ".mlpackage"))]
        for b in bundles:
            bp = os.path.join(root, b)
            if not os.path.islink(bp):  # a link could point at the whole disk
                try:
                    mt = os.stat(bp).st_mtime
                except OSError:
                    mt = None
                yield rel, b, _dir_size(bp), None, mt
        dirs[:] = [d for d in dirs if d not in bundles and not d.startswith(".") and depth < max_depth]
        for f in files:
            if f.lower().endswith(WEIGHT_EXT):
                try:
                    st = os.stat(os.path.join(root, f))
                except OSError:
                    continue
                yield rel, f, st.st_size, (st.st_dev, st.st_ino), st.st_mtime


def _dir_size(p, seen=None, max_files=20000):
    total = 0
    count = 0
    for root, _, files in os.walk(p):
        count += len(files)
        if count > max_files:
            break
        for f in files:
            try:
                st = os.stat(os.path.join(root, f))
            except OSError:
                continue
            if seen is not None:
                if (st.st_dev, st.st_ino) in seen:
                    continue
                seen.add((st.st_dev, st.st_ino))
            total += st.st_size
    return total


EMPTY_MODELS = {"measured": False, "count": 0, "gb": 0, "families": [], "runtimes": []}


def collect_models(home, yr, sources, act=None):
    """Models on disk. The day each one landed (its newest weight file) also counts as a day with
    local AI."""
    act = act or Activity(yr)
    models = []        # (runtime, family or None, size)
    seen_files = set()  # (st_dev, st_ino): the same bytes count once, whatever links point at them
    seen_bases = set()  # real paths of folders already walked (symlinked caches count once)
    extra = [0]         # projector files: their size counts, they are not models of their own

    def new_base(base):
        if not _isdir(base):
            return False
        real = os.path.realpath(str(base))
        if real in seen_bases:
            return False
        seen_bases.add(real)
        return True

    def add_files(runtime, base):
        if not new_base(base):
            return False
        by_key = {}  # (folder, name without shard suffix): shards of one model count once
        for rel, name, size, ident, mt in _walk_weights(base):
            if size < MIN_WEIGHTS_BYTES or (ident and ident in seen_files):
                continue
            if ident:
                seen_files.add(ident)
            low = name.lower()
            if "mmproj" in low or "projector" in low:
                extra[0] += size
                continue
            key = (rel, SHARD_RX.sub("", low))
            fam = family_of(name) or family_of(rel)
            f0, total, t0 = by_key.get(key, (fam, 0, None))
            by_key[key] = (f0 or fam, total + size, max(t0 or 0, mt or 0) or None)
        for fam, total, mt in by_key.values():
            models.append((runtime, fam, total))
            if mt:
                act.add_ts(mt)
        return bool(by_key)

    if add_files("QVAC", home / ".qvac" / "models"):
        sources.add("models:qvac")

    # Ollama: one model per weights layer (other tags of the same model and cloud models do not count).
    oll_roots = [env_path("OLLAMA_MODELS", home / ".ollama" / "models")]
    if SCAN["real_home"] and sys.platform.startswith("linux"):
        oll_roots.append(Path("/usr/share/ollama/.ollama/models"))  # the Linux service install
    blob_seen, weight_digests = set(), set()
    for oll in oll_roots:
        man_root = oll / "manifests"
        if not _isdir(man_root) or not new_base(oll):
            continue
        for root, _, files in os.walk(str(man_root)):
            for f in files:
                man = _read_json(Path(root, f), 256 * 1024)
                layers = man.get("layers") if isinstance(man, dict) else None
                if not isinstance(layers, list):
                    continue
                layers = [x for x in layers if isinstance(x, dict)]
                weights = [x for x in layers if str(x.get("mediaType", "")).endswith(".model")
                           and _int(x.get("size")) >= MIN_WEIGHTS_BYTES]
                if not weights:
                    if _is_cloud_model(Path(root).name + ":" + f):
                        SCAN["ollama_cloud"] = True
                    continue
                if weights[0].get("digest") in weight_digests:
                    continue
                weight_digests.add(weights[0].get("digest"))
                size = 0
                for x in layers:
                    dg = x.get("digest")
                    if dg and dg not in blob_seen:
                        blob_seen.add(dg)
                        size += _int(x.get("size"))
                        try:
                            st = os.stat(str(oll / "blobs" / str(dg).replace(":", "-")))
                            seen_files.add((st.st_dev, st.st_ino))  # LM Studio links to these blobs
                        except OSError:
                            pass
                models.append(("Ollama", family_of(Path(root).name), size))
                sources.add("models:ollama")
                try:
                    act.add_ts(os.stat(os.path.join(root, f)).st_mtime)  # the manifest is written at pull time
                except OSError:
                    pass

    for runtime, base in (
        ("LM Studio", home / ".lmstudio" / "models"),
        ("LM Studio", home / ".cache" / "lm-studio" / "models"),
        ("llama.cpp", home / ".cache" / "llama.cpp"),
        ("llama.cpp", home / "Library" / "Caches" / "llama.cpp"),
        ("Jan", home / "jan" / "models"),
        ("Jan", home / "Library" / "Application Support" / "Jan" / "data" / "models"),
        ("GPT4All", home / "Library" / "Application Support" / "nomic.ai" / "GPT4All"),
        ("GPT4All", home / ".local" / "share" / "nomic.ai" / "GPT4All"),
    ):
        if add_files(runtime, base):
            sources.add("models:" + runtime.lower().replace(" ", ""))

    # Hugging Face cache: one model per repo folder that holds weights.
    hf_default = home / ".cache" / "huggingface" / "hub"
    if SCAN["real_home"] and os.environ.get("HF_HOME"):
        hf_default = Path(os.environ["HF_HOME"]) / "hub"
    hf = env_path("HF_HUB_CACHE", hf_default)
    if new_base(hf):
        try:
            repos = sorted(hf.glob("models--*"))
        except OSError:
            repos = []
        for repo in repos:
            if not any(True for _ in _walk_weights(repo / "snapshots")):
                continue
            size = _dir_size(str(repo / "blobs"), seen_files) if _isdir(repo / "blobs") else 0
            if size < MIN_WEIGHTS_BYTES:
                continue
            models.append(("Hugging Face", family_of(repo.name), size))
            sources.add("models:huggingface")
            try:
                act.add_ts(os.stat(str(repo / "blobs")).st_mtime)  # changes when a blob is added
            except OSError:
                pass

    if not models:
        return dict(EMPTY_MODELS)
    fam_count = {}
    run_count = {}
    for runtime, fam, _ in models:
        run_count[runtime] = run_count.get(runtime, 0) + 1
        if fam:
            fam_count[fam] = fam_count.get(fam, 0) + 1
    top_fams = sorted(fam_count, key=lambda f: (-fam_count[f], FAMILY_NAMES.index(f)))[:3]
    runtimes = sorted(run_count, key=lambda r: (-run_count[r], RUNTIMES.index(r)))
    return {
        "measured": True,
        "count": len(models),
        "gb": round((sum(x for _, _, x in models) + extra[0]) / GB, 1),
        "families": [{"name": f, "count": fam_count[f]} for f in top_fams],
        "runtimes": runtimes,
    }


# ---------------------------------------------------------------------------
# Sessions on a local model. Only counters and dates are read, never message text.
# Cloud sessions are skipped: they are not local AI.
# ---------------------------------------------------------------------------

TS_RX = re.compile(rb'"timestamp":\s*"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})')
MODEL_RX = re.compile(rb'"model":\s*"([A-Za-z0-9._:/@\-]{1,80})"')
ASSISTANT_RX = re.compile(rb'"type":\s*"assistant"')
OUT_TOK_RX = re.compile(rb'"output_tokens":\s*(\d+)')
IN_TOK_RX = re.compile(rb'"input_tokens":\s*(\d+)')


def _read_bytes(p, limit=512 * 1024 ** 2):
    return _read_regular(p, limit)


def collect_claude_code(home, yr, act, sources):
    """Claude Code sessions that ran on a model served from this machine (ANTHROPIC_BASE_URL on
    localhost in its settings). Without such a gateway every session is a cloud session, and no
    transcript is opened at all."""
    base = env_path("CLAUDE_CONFIG_DIR", home / ".claude") / "projects"
    local_gateway = False
    settings = _read_json(base.parent / "settings.json")
    if isinstance(settings, dict) and isinstance(settings.get("env"), dict):
        local_gateway = is_local_url(settings["env"].get("ANTHROPIC_BASE_URL"))
    if not local_gateway or not _isdir(base):
        return None
    local_sessions = 0
    local_tokens = 0
    first = None
    try:
        projects = [x for x in base.iterdir() if _isdir(x)]
    except OSError:
        projects = []
    for proj in projects:
        for f in proj.glob("*.jsonl"):  # top level only: subagent files are not sessions
            if f.name.startswith("agent-"):
                continue  # older Claude Code versions wrote subagent transcripts at the top level
            try:
                if os.path.getmtime(f) < yr.start_ts:
                    continue
            except OSError:
                continue
            data = _read_bytes(f)
            if not data:
                continue
            stamps = [m.group(1).decode() for m in TS_RX.finditer(data)]
            in_year = [s for s in stamps if s.startswith(str(yr.year))]
            if not in_year or not ASSISTANT_RX.search(data):
                continue
            first = min(first, in_year[0][:10]) if first else in_year[0][:10]
            models = {m.group(1).decode() for m in MODEL_RX.finditer(data)}
            is_claude = lambda m: "claude" in m.lower() or "anthropic" in m.lower()  # noqa: E731
            non_claude = {m for m in models if not is_claude(m) and m != "<synthetic>"}
            if non_claude and not any(is_claude(m) for m in models):
                local_sessions += 1
                local_tokens += sum(int(x) for x in OUT_TOK_RX.findall(data))
                local_tokens += sum(int(x) for x in IN_TOK_RX.findall(data))
                for s in in_year[:: max(1, len(in_year) // 200)]:  # sample: days and hours only
                    act.add_iso(s)
                act.add_iso(in_year[-1])
    if local_sessions:
        sources.add("inference:claude-code")
    return {"id": "claude-code", "local": local_sessions, "tokens": local_tokens, "_first": first}


def _codex_local_providers(home):
    """Provider ids whose base_url is on this machine, from config.toml and from the profile
    layers next to it (<name>.config.toml, what `codex -p <name>` adds on top)."""
    codex_home = env_path("CODEX_HOME", home / ".codex")
    local = set(["ollama", "lmstudio", "oss"])
    cfgs = [codex_home / "config.toml"]
    try:
        cfgs += sorted(x for x in codex_home.glob("*.config.toml"))[:50]
    except OSError:
        pass
    text = ""
    for cfg in cfgs:
        raw = _read_regular(cfg, 1024 * 1024)
        if raw is not None:
            text += "\n" + raw.decode("utf-8", "replace")
    current = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^\[model_providers\.\"?([A-Za-z0-9_.\-]+)\"?\]$", s)
        if m:
            current = m.group(1)
            continue
        if s.startswith("["):
            current = None
            continue
        if current:
            m = re.match(r"^base_url\s*=\s*[\"']([^\"']+)[\"']", s)
            if m and is_local_url(m.group(1)):
                local.add(current)
    return local


CODEX_DB_MAX = 256 * 1024 * 1024


def _codex_threads(codex_home):
    """Newer Codex versions keep sessions in a SQLite file (state_N.sqlite) and delete the old
    JSONL files. Reads only the counter columns (provider, model, tokens, dates), never titles,
    messages or folders. Reads a copy made in a temporary folder, so the live file is never
    locked or written next to; where no temporary folder can be written (a read-only sandbox),
    opens the live file read-only. {} when there is no such file or it cannot be read."""
    try:
        dbs = [x for x in codex_home.glob("state_*.sqlite") if re.match(r"^state_\d+\.sqlite$", x.name)]
    except OSError:
        return {}
    if not dbs:
        return {}
    db = max(dbs, key=lambda x: int(re.findall(r"\d+", x.name)[0]))
    parts = [db, db.with_name(db.name + "-wal")]
    try:
        if not stat.S_ISREG(os.stat(str(db)).st_mode):
            return {}
        total = sum(os.stat(str(x)).st_size for x in parts if x.exists())
    except OSError:
        return {}
    if total > CODEX_DB_MAX:
        return {}
    try:
        td = tempfile.TemporaryDirectory(prefix="wrapped-codex-")
    except OSError:
        td = None
    con = None
    rows = {}
    try:
        if td is not None:
            try:
                for x in parts:
                    if x.exists() and stat.S_ISREG(os.stat(str(x)).st_mode):
                        shutil.copyfile(str(x), os.path.join(td.name, "state.sqlite" + x.name[len(db.name):]))
                con = sqlite3.connect(os.path.join(td.name, "state.sqlite"), timeout=1)
                con.execute("PRAGMA schema_version")
            except (OSError, sqlite3.Error):
                con = None
        if con is None:
            uri = Path(os.path.abspath(str(db))).as_uri()
            for mode in ("mode=ro", "immutable=1"):
                try:
                    con = sqlite3.connect(uri + "?" + mode, uri=True, timeout=1)
                    con.execute("PRAGMA schema_version")
                    break
                except sqlite3.Error:
                    con = None
        if con is None:
            return {}
        cols = {r[1] for r in con.execute("PRAGMA table_info(threads)")}
        if not {"id", "model_provider", "tokens_used", "created_at", "updated_at"} <= cols:
            return {}
        model = "model" if "model" in cols else "''"
        for tid, prov, mdl, tok, c, u in con.execute(
                "SELECT id, model_provider, %s, tokens_used, created_at, updated_at FROM threads" % model):
            try:
                rows[str(tid)] = (str(prov or ""), str(mdl or ""), int(tok or 0), int(c or 0), int(u or c or 0))
            except (TypeError, ValueError):
                continue
    except sqlite3.Error:
        return {}
    finally:
        if con is not None:
            con.close()
        if td is not None:
            td.cleanup()
    return rows


def collect_codex(home, yr, act, sources):
    codex_home = env_path("CODEX_HOME", home / ".codex")
    roots = [codex_home / "sessions", codex_home / "archived_sessions"]
    files = []
    for r in roots:
        if _isdir(r):
            try:
                files.extend(r.rglob("rollout-*.jsonl"))
            except OSError:
                pass
    threads = _codex_threads(codex_home)
    if not files and not threads:
        return None
    local_ids = _codex_local_providers(home)
    local_sessions = 0
    local_tokens = 0
    for tid, (provider, model, tokens, created, updated) in threads.items():
        if not (yr.has_ts(created) or yr.has_ts(updated)):
            continue
        if (provider or "openai") in local_ids and not _is_cloud_model(model):
            local_sessions += 1
            local_tokens += tokens
            act.add_ts(created)
            act.add_ts(updated)
    for f in files:
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$", f.name)
        if m and m.group(1) in threads:
            continue  # the same session, already counted from the SQLite state
        provider = None
        model = ""
        last_total = 0
        stamps = []
        fh = _open_lines(f)
        if fh is None:
            continue
        with fh:
            for line in fh:
                if len(line) > 2_000_000:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(o, dict):
                    continue
                ts = o.get("timestamp")
                if isinstance(ts, str):
                    stamps.append(ts)
                p = o.get("payload") if isinstance(o.get("payload"), dict) else {}
                if o.get("type") == "session_meta":
                    provider = p.get("model_provider") or provider
                if o.get("type") == "turn_context" and isinstance(p.get("model"), str):
                    model = p["model"]
                if p.get("type") == "token_count":
                    info = p.get("info") or {}
                    tot = (info.get("total_token_usage") or {}) if isinstance(info, dict) else {}
                    try:
                        last_total = int(tot.get("input_tokens") or 0) + int(tot.get("output_tokens") or 0)
                    except (TypeError, ValueError):
                        pass
        in_year = [s for s in stamps if s.startswith(str(yr.year))]
        if not in_year:
            continue
        if (provider or "openai") in local_ids and not _is_cloud_model(model):
            local_sessions += 1
            local_tokens += last_total
            act.add_iso(in_year[0])
            act.add_iso(in_year[-1])
    if local_sessions:
        sources.add("inference:codex")
    return {"id": "codex", "local": local_sessions, "tokens": local_tokens}


def _opencode_local_providers(home):
    local = set(LOCAL_PROVIDER_IDS)
    cfgs = [home / ".config" / "opencode" / "opencode.json", home / ".config" / "opencode" / "opencode.jsonc"]
    if os.environ.get("OPENCODE_CONFIG") and SCAN["real_home"]:
        cfgs.append(Path(os.environ["OPENCODE_CONFIG"]))
    for cfg in cfgs:
        raw = _read_regular(cfg, 1024 * 1024)
        if raw is None:
            continue
        text = re.sub(r"^\s*//.*$", "", raw.decode("utf-8", "replace"), flags=re.M)
        text = re.sub(r",(\s*[}\]])", r"\1", text)  # JSONC trailing commas
        try:
            d = json.loads(text)
        except (ValueError, RecursionError):
            continue
        provs = d.get("provider") if isinstance(d, dict) else None
        for pid, prov in (provs.items() if isinstance(provs, dict) else []):
            opts = prov.get("options") if isinstance(prov, dict) else None
            opts = opts if isinstance(opts, dict) else {}
            if is_local_url(opts.get("baseURL") or opts.get("baseUrl")):
                local.add(pid)
    return local


def collect_opencode(home, yr, act, sources):
    data_dir = env_path("XDG_DATA_HOME", home / ".local" / "share") / "opencode"
    db = data_dir / "opencode.db"
    local_ids = _opencode_local_providers(home)
    per_session = {}  # id -> {"ts": [seconds], "local": bool, "tokens": int}

    def add(sid, tc, role, prov, model, ti, to, tr):
        if role != "assistant" or not isinstance(tc, (int, float)):
            return
        x = per_session.setdefault(sid, {"ts": [], "local": False, "tokens": 0})
        x["ts"].append(tc / 1000.0)
        if prov in local_ids and not _is_cloud_model(model):
            x["local"] = True
            x["tokens"] += _int(ti) + _int(to) + _int(tr)

    if os.path.isfile(str(db)):
        try:
            con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
            rows = con.execute(
                "select session_id, time_created, json_extract(data,'$.role'), "
                "json_extract(data,'$.providerID'), json_extract(data,'$.modelID'), "
                "json_extract(data,'$.tokens.input'), json_extract(data,'$.tokens.output'), "
                "json_extract(data,'$.tokens.reasoning') from message"
            ).fetchall()
            con.close()
        except sqlite3.Error as e:
            log("opencode: could not read the database (%s), trying its older file storage" % e.__class__.__name__)
            rows = []
        for row in rows:
            add(*row)
    if not per_session:  # no database, an unreadable one, or an older OpenCode: JSON storage
        msg_root = data_dir / "storage" / "message"
        try:
            sdirs = [x for x in msg_root.iterdir() if _isdir(x)] if _isdir(msg_root) else []
        except OSError:
            sdirs = []
        for sdir in sdirs:
            for f in sdir.glob("*.json"):
                m = _read_json(f)
                if not isinstance(m, dict):
                    continue
                tm = m.get("time") if isinstance(m.get("time"), dict) else {}
                tok = m.get("tokens") if isinstance(m.get("tokens"), dict) else {}
                add(sdir.name, tm.get("created") or 0, m.get("role"), m.get("providerID"), m.get("modelID"),
                    tok.get("input"), tok.get("output"), tok.get("reasoning"))
    local_sessions = local_tokens = 0
    for s in per_session.values():
        ts = [t for t in s["ts"] if yr.has_ts(t)]
        if not ts or not s["local"]:
            continue
        local_sessions += 1
        local_tokens += s["tokens"]
        act.add_ts(min(ts))
        act.add_ts(max(ts))
    if not per_session:
        return None
    if local_sessions:
        sources.add("inference:opencode")
    return {"id": "opencode", "local": local_sessions, "tokens": local_tokens}


OLLAMA_REQ_RX = re.compile(r"\[GIN\] (\d{4})/(\d{2})/(\d{2}) - (\d{2}):\d{2}:\d{2} \|\s*200 \|.*\"(/api/(chat|generate|embed|embeddings)|/v1/(chat/completions|completions|embeddings))\"")


def collect_ollama_requests(home, yr, act, sources):
    logs = home / ".ollama" / "logs"
    if not _isdir(logs):
        return 0
    if SCAN["ollama_cloud"]:
        log("Note: Ollama cloud models are installed, and its log cannot tell local from cloud "
            "requests, so Ollama requests are not counted as local.")
        return 0
    n = 0
    for f in logs.glob("server*.log"):
        fh = _open_lines(f)
        if fh is None:
            continue
        with fh:
            for line in fh:
                m = OLLAMA_REQ_RX.search(line)
                if not m or int(m.group(1)) != yr.year:
                    continue
                try:
                    d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    continue
                if yr.has(d):
                    n += 1
                    act.add_day_hour(d, int(m.group(4)))
    if n:
        sources.add("inference:ollama-log")
    return n


def collect_lmstudio_chats(home, yr, act, sources):
    n = 0
    seen = set()
    for base in (home / ".lmstudio" / "conversations", home / ".cache" / "lm-studio" / "conversations"):
        if not _isdir(base) or os.path.realpath(str(base)) in seen:
            continue
        seen.add(os.path.realpath(str(base)))
        for f in base.rglob("*.conversation.json"):
            try:
                mt = os.path.getmtime(f)
            except OSError:
                continue
            if yr.has_ts(mt):
                n += 1
                act.add_ts(mt)
    if n:
        sources.add("inference:lmstudio-chats")
    return n


# ---------------------------------------------------------------------------
# The QVAC stack
# ---------------------------------------------------------------------------

def _declares_qvac(pkg):
    """True if a package.json depends on a @qvac package and is not itself a QVAC package."""
    d = _read_json(pkg, 512 * 1024)
    if not isinstance(d, dict) or str(d.get("name", "")).startswith("@qvac/"):
        return False
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        deps = d.get(key)
        if isinstance(deps, dict) and any(str(k).startswith("@qvac/") for k in deps):
            return True
    return False


def _qvac_addons(node_modules, found):
    q = Path(node_modules) / "@qvac"
    try:
        names = os.listdir(q)
    except OSError:
        return
    for n in names:
        base = PLATFORM_RX.sub("", n)
        if base == "fabric":
            found["fabric"] = True
        eng = QVAC_ENGINES.get(base)
        if eng:
            found["engines"].add(eng)


FABRIC_ORIGIN_RX = re.compile(rb"(?m)^[ \t]*url[ \t]*=[ \t]*\S*qvac-fabric")


def walk_home(home, max_depth=6, budget_s=60, roots=None):
    """One walk of the home folder for the QVAC stack: projects that depend on it, the Fabric engine
    families installed, and clones of the Fabric engines repo. Counts and booleans only. Nothing is
    run: a repo's .git/config is read as text, never handed to git."""
    found = {"qvac_projects": 0, "engines": set(), "fabric": False, "fabric_source": False}
    t0 = time.time()

    def denied(err):
        try:
            rel = Path(err.filename).relative_to(home).parts
        except (ValueError, TypeError, AttributeError):
            return
        if rel:
            SCAN["denied"].add(rel[0])  # top-level folder name only, never deeper names

    for top in (roots or [home]):
        _walk_one(top, found, denied, t0, max_depth, budget_s)
    return found


def _walk_one(top, found, denied, t0, max_depth, budget_s):
    base_depth = len(Path(top).parts)
    for root, dirs, files in os.walk(str(top), followlinks=False, onerror=denied):
        if time.time() - t0 > budget_s:
            SCAN["truncated"] = True
            break
        depth = len(Path(root).parts) - base_depth
        if ".git" in dirs and not found["fabric_source"]:
            cfg = _read_regular(os.path.join(root, ".git", "config"), 64 * 1024)
            if cfg and FABRIC_ORIGIN_RX.search(cfg):
                found["fabric_source"] = True  # a clone of the Fabric engines repo; only this boolean is kept
        if "package.json" in files and _declares_qvac(os.path.join(root, "package.json")):
            found["qvac_projects"] += 1
        if "node_modules" in dirs:
            _qvac_addons(os.path.join(root, "node_modules"), found)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
                   and not d.endswith(".app") and depth < max_depth]


def collect_qvac_activity(home, yr, act, sources, max_files=50000):
    """Days QVAC wrote to its data folder (model registry, caches, app data). The SDK keeps no usage
    log, so the last write of each file is the trace it leaves: a lower bound, never an estimate.
    Models are counted apart, by collect_models."""
    base = str(home / ".qvac")
    if not _isdir(base):
        return
    seen = 0
    hit = False
    for root, dirs, files in os.walk(base, followlinks=False):
        if root == base:
            dirs[:] = [d for d in dirs if d != "models"]
        for f in files:
            seen += 1
            if seen > max_files:
                break
            try:
                mt = os.lstat(os.path.join(root, f)).st_mtime
            except OSError:
                continue
            if yr.has_ts(mt):
                act.add_ts(mt)
                hit = True
        if seen > max_files:
            break
    if hit:
        sources.add("activity:qvac")


def collect_qvac_cli(home, found):
    """The global QVAC CLI, and the engines it ships with."""
    roots = [home / ".npm-global" / "lib" / "node_modules", home / ".bun" / "install" / "global" / "node_modules"]
    if SCAN["real_home"]:  # system-wide npm roots belong to this machine, not to a --home folder
        roots = [Path("/opt/homebrew/lib/node_modules"), Path("/usr/local/lib/node_modules")] + roots
    roots += sorted((home / ".nvm" / "versions" / "node").glob("*/lib/node_modules"))
    for r in roots:
        cli = r / "@qvac" / "cli"
        if _isdir(cli):
            _qvac_addons(cli / "node_modules", found)
            _qvac_addons(r, found)
            return True
    return False


# ---------------------------------------------------------------------------
# Assemble
# ---------------------------------------------------------------------------

def pick_persona(d):
    """One persona, from local signals only. The first rule that matches wins."""
    m, li, kept, q, r = d["local_models"], d["local_inference"], d["kept_local"], d["qvac"], d["rhythm"]
    fams = m["families"]
    if q["measured"] and q["projects"] >= 3 and len(q["engines"]) >= 2:
        return "fabric-builder"
    if kept["measured"] and kept["tokens"] >= 1000000:
        return "token-keeper"
    if li["measured"] and (li["sessions"] >= 10 or li["requests"] >= 100):
        return "local-native"
    if (m["measured"] and m["count"] >= 3 and fams and fams[0]["name"] in LOYALIST_FAMILIES
            and fams[0]["count"] * 10 >= m["count"] * 6):
        return "family-loyalist"  # one family is 60% of the models or more
    if m["measured"] and len(m["runtimes"]) >= 3:
        return "runtime-hopper"
    if (r["measured"] and r["active_days"] >= 5 and r["peak_hour"] is not None
            and (r["peak_hour"] >= 22 or r["peak_hour"] <= 4)):
        return "night-runner"
    if m["measured"] and (m["count"] >= 20 or m["gb"] >= 100):
        return "model-collector"
    return "local-curious"


def longest_streak(days):
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best


def _guard(label, fn, default):
    try:
        return fn()
    except Exception as e:  # one broken source must not stop the others; no path is printed
        log("  skipped %s (%s)" % (label, e.__class__.__name__))
        return default


def collect(home, year, today, project_dirs=None):
    SCAN.update(real_home=Path(home).resolve() == Path.home().resolve(), ollama_cloud=False,
                denied=set(), truncated=False)
    yr = Year(year, today)
    act = Activity(yr)
    sources = set()
    t0 = time.time()
    log("Local AI Wrapped reads sizes, dates and counters of local AI tools in your home folder. It never "
        "reads your prompts, code or documents, runs nothing it finds, sends nothing, and writes only to out/.")
    log("Scanning local models...")
    models = _guard("local models", lambda: collect_models(home, yr, sources, act), dict(EMPTY_MODELS))
    log("Looking for sessions that ran on a local model...")
    tools = []
    for fn in (collect_opencode, collect_codex, collect_claude_code):
        r = _guard(fn.__name__.replace("collect_", ""), lambda fn=fn: fn(home, yr, act, sources), None)
        if r and r["local"]:
            tools.append(r)
    ollama_req = _guard("Ollama log", lambda: collect_ollama_requests(home, yr, act, sources), 0)
    lms_chats = _guard("LM Studio chats", lambda: collect_lmstudio_chats(home, yr, act, sources), 0)
    _guard("QVAC data folder", lambda: collect_qvac_activity(home, yr, act, sources), None)
    log("Looking for projects built on QVAC...")
    found = _guard("home folder walk", lambda: walk_home(home, roots=project_dirs),
                   {"qvac_projects": 0, "engines": set(), "fabric": False, "fabric_source": False})
    cli = _guard("QVAC CLI", lambda: collect_qvac_cli(home, found), False)
    engines = [e for e in ENGINE_NAMES if e in found["engines"]]
    if found["qvac_projects"]:
        sources.add("qvac:projects")
    if engines:
        sources.add("qvac:engines")
    if cli:
        sources.add("qvac:cli")

    local_sessions = sum(t["local"] for t in tools)
    local_tokens = sum(t["tokens"] for t in tools)
    used = [t["id"] for t in tools] + (["ollama"] if ollama_req else []) + (["lm-studio"] if lms_chats else [])
    used.sort(key=TOOLS.index)
    notes = []
    for t in tools:
        f = t.get("_first")
        if f and f > "%d-02-01" % year:
            notes.append("Claude Code keeps recent transcripts only: the oldest one on disk is from %s, "
                         "so earlier local sessions are not counted." % f)
    if SCAN["denied"]:
        notes.append("Could not read %s (permission denied): what is inside is not counted."
                     % ", ".join(sorted(SCAN["denied"])[:5]))
    if SCAN["truncated"]:
        notes.append("The home folder is very large: the project search stopped early, so QVAC counts "
                     "are partial.")

    days = act.days()
    hours = act.hours()
    weekly = [0] * 53
    for d in days:
        weekly[min(52, (d - yr.start).days // 7)] += 1
    month_days = [0] * 12
    for d in days:
        month_days[d.month - 1] += 1
    data = {
        "schema": SCHEMA_ID,
        "year": year,
        "generated": today.isoformat(),
        "collector": VERSION,
        "persona": "local-curious",
        "local_models": models,
        "local_inference": {
            "measured": bool(local_sessions or ollama_req or lms_chats),
            "sessions": local_sessions + lms_chats,
            "requests": ollama_req,
            "tokens": local_tokens,
            "tools": used,
        },
        "kept_local": {
            "measured": local_tokens > 0,
            "tokens": local_tokens,
            "text_mb": round(local_tokens * BYTES_PER_TOKEN / 1e6, 2),
        },
        "qvac": {
            "measured": bool(found["qvac_projects"] or engines or cli or found["fabric_source"]),
            "projects": found["qvac_projects"],
            "engines": engines,
            "fabric": bool(found["fabric"]),
            "cli": bool(cli),
            "fabric_source": bool(found["fabric_source"]),
        },
        "rhythm": {
            "measured": bool(days),
            "active_days": len(days),
            "longest_streak": longest_streak(days),
            "peak_hour": hours.index(max(hours)) if any(hours) else None,
            "busiest_month": (month_days.index(max(month_days)) + 1) if days else None,
            "weekly": weekly,
        },
        "sources": sorted(sources),
    }
    data["persona"] = pick_persona(data)
    log("Done in %.0f s." % (time.time() - t0))
    for n in notes:
        log("Note: " + n)
    return data


# ---------------------------------------------------------------------------
# Validation: a small JSON Schema subset interpreter plus leak checks
# ---------------------------------------------------------------------------

LEAK_PATTERNS = [
    ("a file path", re.compile(r"(/Users/|/home/|/root/|/private/|/var/|/tmp/|[A-Za-z]:\\\\|~/)")),
    ("an email address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("a URL", re.compile(r"[a-z][a-z0-9+.-]*://", re.I)),
    # Key prefixes need a boundary before them and a real key's length after: "Desk-assistant" is a name.
    ("a key or token", re.compile(r"(?<![A-Za-z0-9])((sk|rk|pk)[-_][A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{10,}|"
                                  r"github_pat_|glpat-|hf_[A-Za-z0-9]{10,}|npm_[A-Za-z0-9]{10,}|xai-[A-Za-z0-9]{8,}|"
                                  r"gsk_[A-Za-z0-9]{8,}|xox[abpr]-|A(KIA|SIA)[0-9A-Z]{12}|AIza[0-9A-Za-z_-]{20}|"
                                  r"-----BEGIN|eyJ[A-Za-z0-9_-]{10,}\.)")),
    ("a long hex or base64 string", re.compile(r"[A-Fa-f0-9]{16,}|[A-Za-z0-9+/]{32,}={0,2}")),
    ("a host name", re.compile(r"\b[A-Za-z0-9-]+\.(local|lan|internal|corp|intranet|home|localdomain)\b", re.I)),
    ("a control character", re.compile(r"[\x00-\x1f\x7f]")),
    ("an IP address", re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")),
]


def _check(node, schema, path, errors):
    t = schema.get("type")
    types = t if isinstance(t, list) else [t] if t else []
    pyt = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}

    def type_ok(x, name):
        if name == "integer":
            return isinstance(x, int) and not isinstance(x, bool)
        if name == "number":
            return isinstance(x, (int, float)) and not isinstance(x, bool)
        return isinstance(x, pyt[name])

    if types and not any(type_ok(node, n) for n in types):
        errors.append("%s: expected %s" % (path or "/", "/".join(types)))
        return
    # Messages name the field, never its value: an agent reads them, and values are the user's.
    if "const" in schema and node != schema["const"]:
        errors.append("%s: not the expected value" % path)
    if "enum" in schema and node not in schema["enum"]:
        errors.append("%s: not an allowed value" % path)
    if isinstance(node, float) and not math.isfinite(node):
        errors.append("%s: not a finite number" % path)
        return
    if isinstance(node, (int, float)) and not isinstance(node, bool):
        if "minimum" in schema and node < schema["minimum"]:
            errors.append("%s: below %s" % (path, schema["minimum"]))
        if "maximum" in schema and node > schema["maximum"]:
            errors.append("%s: above %s" % (path, schema["maximum"]))
    if isinstance(node, str):
        if len(node) > schema.get("maxLength", 10 ** 9):
            errors.append("%s: longer than %d characters" % (path, schema["maxLength"]))
        if "pattern" in schema and not re.search(schema["pattern"], node):
            errors.append("%s: has characters that are not allowed" % path)
    if isinstance(node, list):
        if len(node) > schema.get("maxItems", 10 ** 9):
            errors.append("%s: more than %d items" % (path, schema["maxItems"]))
        if len(node) < schema.get("minItems", 0):
            errors.append("%s: fewer than %d items" % (path, schema["minItems"]))
        if schema.get("uniqueItems") and len(set(json.dumps(x, sort_keys=True) for x in node)) != len(node):
            errors.append("%s: duplicate items" % path)
        if "items" in schema:
            for i, x in enumerate(node):
                _check(x, schema["items"], "%s/%d" % (path, i), errors)
    if isinstance(node, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in node:
                errors.append("%s: missing %s" % (path or "/", k))
        if schema.get("additionalProperties") is False:
            for k in node:
                if k not in props:
                    errors.append("%s: unexpected field %r" % (path or "/", k))
        for k, sub in props.items():
            if k in node:
                _check(node[k], sub, "%s/%s" % (path, k), errors)


def validate(data, raw_text=None):
    """Return a list of problems. Empty list means safe to render."""
    errors = []
    try:
        schema = json.loads(SCHEMA_PATH.read_text())
    except (OSError, ValueError) as e:
        return ["cannot read schema (%s)" % e]
    _check(data, schema, "", errors)
    text = raw_text if raw_text is not None else json.dumps(data)
    if len(text.encode()) > 16 * 1024:
        errors.append("/: file is larger than 16 KB, aggregates never need that much")
    # Leak scan on every string.
    strings = []

    def walk(n, p):
        if isinstance(n, dict):
            for k, v in n.items():
                walk(v, p + "/" + k)
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, "%s/%d" % (p, i))
        elif isinstance(n, str):
            strings.append((p, n))

    walk(data, "")
    me = _identity_tokens()
    vocab = set(FAMILY_NAMES + RUNTIMES + TOOLS + PERSONAS + SOURCES + ENGINE_NAMES + [SCHEMA_ID])
    for p, s in strings:
        for label, rx in LEAK_PATTERNS:
            if rx.search(s):
                errors.append("%s: looks like %s" % (p, label))
        flat = re.sub(r"[\s._-]+", "", s.lower())
        if s not in vocab and any(m in flat for m in me):
            errors.append("%s: contains this machine's user, host or git name" % p)
    return errors


def _identity_tokens():
    """This machine's user name, host name and git identity (read from ~/.gitconfig as text),
    without separators."""
    raw = [os.environ.get("USER"), os.environ.get("USERNAME")]
    try:
        import pwd
        raw.append(pwd.getpwuid(os.getuid()).pw_name)
    except (ImportError, KeyError, AttributeError, OSError):
        pass
    try:
        raw += socket.gethostname().split(".")
    except OSError:
        pass
    gc = _read_regular(Path.home() / ".gitconfig", 256 * 1024)
    for m in re.finditer(r"^\s*(name|email)\s*=\s*(.+)$", (gc or b"").decode("utf-8", "replace"), re.M):
        v = m.group(2).strip().strip('"')
        raw.append(v.split("@")[0] if m.group(1) == "email" else v)
    out = set()
    for v in raw:
        t = re.sub(r"[\s._-]+", "", (v or "").lower())
        if len(t) >= 4 and t not in ("localhost", "macbook", "local"):
            out.add(t)
    return out


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def write_json(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=True, allow_nan=False) + "\n")
    os.replace(tmp, path)


def load_json(path):
    raw = path.read_text()
    return json.loads(raw), raw


COVERAGE_PROBES = [  # (label, path under home): folders whose absence or refusal changes a card
    ("QVAC data", ".qvac"), ("Ollama", ".ollama"), ("LM Studio", ".lmstudio"),
    ("Hugging Face cache", ".cache/huggingface"), ("Codex sessions", ".codex"),
    ("OpenCode sessions", ".local/share/opencode"), ("Documents", "Documents"),
]


def coverage(data, home):
    """Plain lines saying what could not be found or read, and how to fix it. Names only generic
    app folders, never a project or file name, and never a number from the data."""
    lines = []
    for label, rel in COVERAGE_PROBES:
        try:
            os.stat(str(home / rel))
            os.listdir(str(home / rel))
        except PermissionError:
            lines.append("%s: %s" % (label, _refusal()))
        except OSError:
            pass
    for name in sorted(SCAN["denied"]):
        lines.append("Could not read ~/%s (permission denied): QVAC projects in it are not counted." % name)
    m, li = data["local_models"], data["local_inference"]
    if not m["measured"]:
        lines.append("No local models found (QVAC, Ollama, LM Studio, Hugging Face, llama.cpp, Jan, GPT4All): "
                     "the models and top families cards are hidden.")
    elif not m["families"]:
        lines.append("No known model family among your models: the top families card is hidden.")
    if not li["measured"]:
        lines.append("No logged local inference (OpenCode or Codex on a local provider, Ollama's server log, "
                     "LM Studio chats): the Kept local card is hidden.")
    elif not data["kept_local"]["measured"]:
        lines.append("No token counts from a local model (only OpenCode and Codex log them): the Kept local "
                     "card shows sessions or requests instead.")
    if not data["qvac"]["measured"]:
        lines.append("No project built on QVAC found: the Built on QVAC card is hidden.")
    if not data["rhythm"]["measured"]:
        lines.append("No dated local AI activity this year (model downloads, local sessions, QVAC data): "
                     "the Your year card is hidden.")
    if SCAN["truncated"]:
        lines.append("The project search stopped early (very large home folder): QVAC counts are partial. "
                     "Use --project-dir to point at your code folders.")
    if in_agent_sandbox():
        lines.append("Running inside an agent sandbox: videos and PNG cards cannot be made here. Run "
                     "`python3 wrapped.py all --open` in your own terminal.")
    return lines


def _refusal():
    if in_agent_sandbox():
        return "refused by the agent's sandbox; the run outside the sandbox can read it."
    if sys.platform == "darwin":
        return ("refused by macOS. Allow the app that runs this (Terminal, your agent) in System Settings > "
                "Privacy & Security > Files and Folders, or run the command in your own terminal.")
    return "permission denied. Allow access to that folder, or run the command in your own terminal."


def preflight(home):
    """Before any scan: what will work here. Reads nothing but whether a few app folders can be
    listed, and prints no number from them. Returns the exit code: 0 ready, 1 not ready."""
    print("Local AI Wrapped check: nothing scanned, nothing written.")
    print("Python %d.%d: OK." % sys.version_info[:2])
    if os.name == "nt":
        print("Windows: not supported yet (macOS and Linux only).\nVerdict: not ready.")
        return 1
    print("System: %s: OK." % ("macOS" if sys.platform == "darwin" else "Linux"))
    print("Places where local AI leaves traces:")
    readable = refused = 0
    for label, rel in COVERAGE_PROBES:
        try:
            os.listdir(str(home / rel))
            state = "readable"
            readable += 1
        except PermissionError:
            state = _refusal()
            refused += 1
        except OSError:
            state = "not on this machine"
        print("  %s: %s" % (label, state))
    if in_agent_sandbox():
        print("Videos: inside an agent sandbox. The scan works here, but the videos need the command run "
              "outside the sandbox (the user approves it), or Save video in the page.")
    elif find_chrome():
        print("Videos: a local Chrome, Chromium, Edge or Brave was found: OK.")
    else:
        print("Videos: no Chrome, Chromium, Edge or Brave found. The animation works; save the video from "
              "the page in Chrome or Safari.")
    total = len(COVERAGE_PROBES)
    if readable == 0 and refused == 0:
        print("Verdict: ready, but no local AI app folder was found: the Wrapped will be short.")
    elif refused:
        print("Verdict: ready, %d of %d places readable. %d refused: allow access, or run the command "
              "outside the sandbox or in your own terminal, or those cards may be empty." % (readable, total, refused))
    else:
        print("Verdict: ready, %d of %d places readable." % (readable, total))
    print("Next: python3 wrapped.py all --open")
    return 0


def cards_with_data(data):
    m, li, q = data["local_models"], data["local_inference"], data["qvac"]
    return sum([bool(m["measured"] and m["count"]),
                bool(m["measured"] and m["families"]),
                bool(data["kept_local"]["measured"] or li["sessions"] or li["requests"]),
                bool(q["measured"] and (q["projects"] or q["engines"])),
                bool(data["rhythm"]["measured"])])


def summary(data):
    """The numbers, for the user's own terminal (--show). Agents never ask for it."""
    def n(x):
        return "{:,}".format(x) if isinstance(x, int) else str(x)

    rows = []
    m = data["local_models"]
    rows.append(("Local models", "%s, %s GB" % (n(m["count"]), m["gb"]) if m["measured"] else "not found"))
    rows.append(("Top families", ", ".join("%s (%s)" % (f["name"], n(f["count"])) for f in m["families"]) or "none"))
    rows.append(("Runtimes", ", ".join(m["runtimes"]) or "none"))
    k, li = data["kept_local"], data["local_inference"]
    rows.append(("Tokens kept local", n(k["tokens"]) if k["measured"] else "not logged"))
    rows.append(("Local sessions", "%s sessions, %s Ollama requests" % (n(li["sessions"]), n(li["requests"]))
                 if li["measured"] else "not logged"))
    q = data["qvac"]
    rows.append(("Built on QVAC", ("%s projects, Fabric engines: %s" % (n(q["projects"]), ", ".join(q["engines"]) or "none"))
                 if q["measured"] else "not found"))
    r = data["rhythm"]
    rows.append(("Days with local AI", "%s (longest streak %s)" % (n(r["active_days"]), n(r["longest_streak"]))
                 if r["measured"] else "none"))
    rows.append(("Persona", data["persona"]))
    w = max(len(x) for x, _ in rows)
    return "\n".join("  %s  %s" % (x.ljust(w), y) for x, y in rows)


def render(data, out_html):
    tpl = TEMPLATE_PATH.read_text()
    marker = '<script id="wrapped-data" type="application/json">null</script>'
    if marker not in tpl:
        raise SystemExit("template is missing its data slot; do not edit template/wrapped.html")
    payload = json.dumps(data, ensure_ascii=True).replace("</", "<\\/")
    html = tpl.replace(marker, '<script id="wrapped-data" type="application/json">%s</script>' % payload)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html)
    return out_html


def find_chrome():
    cands = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        p = shutil.which(name)
        if p:
            return p
    return None


FORMATS = {"1x1": (1080, 1080), "4x5": (1080, 1350), "9x16": (1080, 1920)}


def _run_browser(cmd, timeout):
    """Run a headless browser in its own process group. If the agent that called us is killed,
    the browser still finishes and exits by itself instead of aborting mid-render (macOS would
    show a crash dialog). On our own timeout, stop the whole group gently."""
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=(os.name != "nt"))
    except OSError:
        return False
    try:
        proc.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        if hasattr(os, "killpg"):
            try:
                os.killpg(proc.pid, 15)  # SIGTERM to the browser and its helpers
            except OSError:
                pass
        else:
            proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        return False


class _CdpPipe:
    """Chrome DevTools protocol over --remote-debugging-pipe (fd 3 in, fd 4 out): no port, no network."""

    def __init__(self, wfd, rfd):
        self.w, self.r, self.buf, self.n = wfd, rfd, b"", 0

    def call(self, method, params=None, session=None, timeout=60):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode() + b"\0"
        while data:
            data = data[os.write(self.w, data):]
        deadline = time.time() + timeout
        while True:
            while b"\0" in self.buf:
                raw, self.buf = self.buf.split(b"\0", 1)
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                if m.get("id") == self.n:
                    if "error" in m:
                        raise RuntimeError(str(m["error"].get("message", "browser error")))
                    return m.get("result", {})
            left = deadline - time.time()
            if left <= 0 or not select.select([self.r], [], [], left)[0]:
                raise TimeoutError("browser did not answer")
            chunk = os.read(self.r, 1 << 20)
            if not chunk:
                raise RuntimeError("browser closed")
            self.buf += chunk


def _name_hash(name):
    """'&name=...' for the page's URL hash. The name never goes into wrapped.json: it is drawn on
    the card only. Already checked against NAME_RX; percent-encoded so '+' and spaces survive."""
    if not name:
        return ""
    enc = "".join(c if (c.isascii() and c.isalnum()) or c in "._-" else
                  "".join("%%%02X" % b for b in c.encode("utf-8")) for c in name)
    return "&name=" + enc


def videos(html_path, formats=("9x16", "4x5", "1x1"), name=None):
    """Encode the animation to MP4 (H.264, 30 fps) inside a local headless Chrome, frame by frame."""
    if in_agent_sandbox():
        log("Skipped videos: a browser cannot start inside this agent's sandbox. Run `python3 wrapped.py all "
            "--open` in your own terminal, or open the HTML and press Save video.")
        return []
    if os.name == "nt":
        log("Video export from the terminal is not supported on Windows yet: open the HTML and press Save video.")
        return []
    chrome = find_chrome()
    if not chrome:
        log("No Chrome, Chromium, Edge or Brave found. Open the HTML in Chrome or Safari and press Save video.")
        return []
    import fcntl
    made = []
    html_path = Path(html_path).resolve()
    with tempfile.TemporaryDirectory(prefix="wrapped-chrome-") as profile:
        to_chrome_r, to_chrome_w = os.pipe()
        from_chrome_r, from_chrome_w = os.pipe()

        def child():
            os.setsid()  # its own process group: an agent killing us never kills it mid-render
            a = fcntl.fcntl(to_chrome_r, fcntl.F_DUPFD, 10)
            b = fcntl.fcntl(from_chrome_w, fcntl.F_DUPFD, 10)
            os.dup2(a, 3)
            os.dup2(b, 4)

        cmd = [chrome, "--headless=new", "--remote-debugging-pipe", "--user-data-dir=%s" % profile,
               "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
               "--disable-background-networking", "--disable-component-update", "--disable-default-apps",
               "--mute-audio", "--hide-scrollbars", "about:blank"]
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, preexec_fn=child, close_fds=False)
        except OSError:
            return []
        os.close(to_chrome_r)
        os.close(from_chrome_w)
        pipe = _CdpPipe(to_chrome_w, from_chrome_r)
        try:
            target = pipe.call("Target.createTarget", {"url": html_path.as_uri() + "#export=9x16" + _name_hash(name)})
            sid = pipe.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
            deadline = time.time() + 30
            while True:  # the page loads after createTarget returns: wait for the template to be ready
                r = pipe.call("Runtime.evaluate", {"expression": "!!(window.WRAPPED && document.title === 'ready')",
                                                   "returnByValue": True}, session=sid)
                if (r.get("result") or {}).get("value") is True:
                    break
                if time.time() > deadline:
                    raise TimeoutError("page did not load")
                time.sleep(0.2)
            for fmt in formats:
                log("Encoding %s video..." % fmt.replace("x", ":"))
                expr = "WRAPPED.ready.then(function () { return WRAPPED.mp4Base64(%s); })" % json.dumps(fmt)
                res = pipe.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True,
                                                     "returnByValue": True}, session=sid, timeout=600)
                val = (res.get("result") or {}).get("value")
                if not isinstance(val, str) or not val:
                    why = pipe.call("Runtime.evaluate", {"expression": "WRAPPED.mp4Error()", "returnByValue": True},
                                    session=sid).get("result", {}).get("value")
                    log("This browser could not encode MP4 (%s). Open the HTML in Chrome or Safari and press "
                        "Save video." % (why or "unknown reason"))
                    break
                out = html_path.parent / ("local-ai-wrapped-2026-%s.mp4" % fmt)
                out.write_bytes(base64.b64decode(val))
                made.append(out)
            try:
                pipe.call("Browser.close", timeout=10)
            except (RuntimeError, TimeoutError, OSError):
                pass
        except (RuntimeError, TimeoutError, OSError, KeyError) as e:
            log("Video export stopped (%s). Open the HTML and press Save video." % e.__class__.__name__)
        finally:
            for fd in (to_chrome_w, from_chrome_r):
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, 15)
                except OSError:
                    proc.terminate()
                proc.wait(timeout=10)
    return made


_SANDBOXED = []


def in_agent_sandbox():
    """True inside an agent's sandbox, where a browser cannot start: it aborts, and macOS shows
    the user a crash dialog. Codex's CLI (CODEX_SANDBOX=seatbelt) and Gemini CLI (SANDBOX) say so
    in the environment; the Codex app does not, so on macOS the system is asked directly whether
    this process runs under a sandbox profile (sandbox_check in libSystem)."""
    if not _SANDBOXED:
        flag = bool(os.environ.get("CODEX_SANDBOX") or os.environ.get("SANDBOX"))
        if not flag and sys.platform == "darwin":
            try:
                import ctypes
                check = ctypes.CDLL("/usr/lib/libSystem.dylib").sandbox_check
                check.restype = ctypes.c_int
                check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
                flag = check(os.getpid(), None, 0) == 1
            except (OSError, AttributeError, TypeError):
                flag = False
        _SANDBOXED.append(flag)
    return _SANDBOXED[0]


def cards(html_path, name=None):
    if in_agent_sandbox():
        log("Skipped cards: a browser cannot start inside this agent's sandbox. Open the HTML and press "
            "Save card, or run `python3 wrapped.py all --open` in your own terminal.")
        return []
    chrome = find_chrome()
    if not chrome:
        log("No Chrome, Chromium, Edge or Brave found. Open the HTML and use Save card instead.")
        return []
    made = []
    for fmt, (w, h) in FORMATS.items():
        png = Path(html_path).resolve().parent / ("local-ai-wrapped-2026-%s.png" % fmt)  # next to the HTML
        url = Path(html_path).resolve().as_uri() + "#export=" + fmt + _name_hash(name)
        # A throwaway profile per run: never touch the user's open browser or its profile, and keep
        # the browser's own background traffic (updates, sync) off while it draws the card.
        with tempfile.TemporaryDirectory(prefix="wrapped-chrome-") as profile:
            cmd = [chrome, "--headless=new", "--user-data-dir=%s" % profile, "--disable-gpu",
                   "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
                   "--disable-extensions", "--disable-sync", "--disable-background-networking",
                   "--disable-component-update", "--disable-default-apps", "--mute-audio",
                   "--force-device-scale-factor=1", "--window-size=%d,%d" % (w, h),
                   "--virtual-time-budget=6000", "--screenshot=%s" % png, url]
            for _ in range(2):  # under heavy load a headless screenshot can exit without writing: try twice
                if _run_browser(cmd, 90) and png.exists():
                    break
        if png.exists():
            made.append(png)
    if not made:
        log("No PNG was written. Open the HTML and press Save card.")
    return made


def open_file(p):
    """Open the page in the default browser. True when the system accepted it (macOS `open`
    works inside Codex's sandbox too), False when it could not."""
    if os.environ.get("WRAPPED_NO_OPEN"):  # tests and CI: never pop a browser
        print("(WRAPPED_NO_OPEN set: not opening %s)" % p)
        return False
    try:
        if os.name == "nt":
            os.startfile(str(p))  # noqa
            return True
        cmd = ["open", str(p)] if sys.platform == "darwin" else ["xdg-open", str(p)]
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=15).returncode == 0
    except subprocess.TimeoutExpired:
        return True  # some openers wait for the browser: it was started
    except OSError:
        return False


NAME_RX = re.compile("^[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff][A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff ._'+-]{0,23}$")


def _scan_args(p):
    p.add_argument("--home", help="folder to scan instead of your home folder (tests)")
    p.add_argument("--year", type=int, default=2026)
    p.add_argument("--today", help="YYYY-MM-DD, defaults to today")
    p.add_argument("--exclude", action="append", default=[],
                   help="folder name to skip when looking for QVAC projects (repeatable)")
    p.add_argument("--project-dir", action="append", default=[],
                   help="look for QVAC projects only in this folder (repeatable)")
    p.add_argument("--show", action="store_true",
                   help="also print your numbers here (for your own terminal: agents leave it off)")


def _scan(args):
    home = Path(args.home).expanduser().resolve() if args.home else Path.home()
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    SKIP_DIRS.update(x.strip() for x in args.exclude if x.strip())
    pdirs = [Path(x).expanduser().resolve() for x in args.project_dir] or None
    data = collect(home, args.year, today, pdirs)
    errs = validate(data)
    if errs:
        log("The collected data failed validation, nothing written:")
        for e in errs:
            log("  " + e)
        return None, home
    return data, home


def _report(data, home, show):
    """What an agent relays: which cards have data and what is missing. Numbers only with --show."""
    if show:
        print(summary(data))
        print()
    n = cards_with_data(data)
    print("Cards with data: %d of %d." % (n, TOTAL_CARDS))
    missing = coverage(data, home)
    if missing:
        print("\nCould not read or find:")
        for m in missing:
            print("  - " + m)
    if n <= 2:
        print("\nYour Wrapped will be short: only %d card%s have data. See the list above to add more."
              % (n, "" if n == 1 else "s"))


def _agent_message(data, home, made, opened, tried_video=True, rerun=None):
    """The whole last message, written by the script so the agent only relays it: it carries the
    file paths, the card count and the gaps, never a number from the scan. Printed when the output
    goes to a program (an agent), not to a person's terminal. Small local models copy a message from
    the command output far more reliably than they follow a rule read once at the start."""
    mp4 = [str(m) for m in made if m.suffix == ".mp4"]
    png = [str(m) for m in made if m.suffix == ".png"]
    html = [str(m) for m in made if m.suffix == ".html"]
    here = Path(__file__).resolve().parent
    lines = ["Your Local AI Wrapped 2026 is ready."]
    if mp4:
        lines += ["", "Videos:"] + ["  " + p for p in mp4]
    if png:
        lines += ["", "Cards:"] + ["  " + p for p in png]
    lines += ["", "Animation:"] + ["  " + p for p in html]
    lines += [""]
    if opened:
        lines.append("Your numbers are in the animation that just opened. I only saw which cards have data.")
    else:
        lines.append("Open the animation file above to see your numbers. I only saw which cards have data.")
    if not mp4 and tried_video:
        lines.append("The videos could not be made here. Press Save video under the animation to get the MP4,")
        lines.append("or run this in your own terminal for all three formats:")
        lines.append("  cd %s && python3 wrapped.py all --open" % here)
    lines.append("Want your name on it? Type it in the field under the animation, then press Save video.")
    if mp4:
        lines.append("Post the 9:16 MP4 as a story, the 4:5 MP4 in a feed.")
    lines += ["", "Cards with data: %d of %d." % (cards_with_data(data), TOTAL_CARDS)]
    missing = [m for m in coverage(data, home) if not m.startswith("Running inside an agent sandbox")]
    if missing:
        lines.append("Missing:")
        lines += ["  - " + m for m in missing]
    lines += ["", "The script made everything on this machine and uploaded nothing."]
    print("\n" + "=" * 72)
    if rerun:
        print("FOR THE AGENT: your sandbox stopped the browser that makes the videos. If your tool can run "
              "a command outside the sandbox once the user approves it (in Codex: run it again with "
              "escalated permissions), do that now for this one command, from %s:\n  %s\nthen send "
              "the message that run prints. Ask for nothing wider. If you cannot, reply with the message "
              "between the lines below, as it is. Either way, do not open, read or summarise any file in "
              "out/: the user's numbers stay out of this chat." % (here, rerun))
    else:
        print("FOR THE AGENT: your work is done. Do not open, read or summarise any file in out/: the "
              "user's numbers stay out of this chat. Reply to the user with the message between the lines, "
              "as it is, and add nothing about their numbers.")
    print("-" * 72)
    print("\n".join(lines))
    print("-" * 72)


def _check_name(name):
    if name is not None and name.strip() and not NAME_RX.match(name.strip()):
        log("Name: letters, digits, spaces and . _ ' + - only, up to 24 characters.")
        return False
    return True


NO_NUMBERS = "Your numbers are in these files only: this output does not show them."


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wrapped.py", description="Local AI Wrapped 2026. Reads this machine, sends nothing.")
    sub = ap.add_subparsers(dest="cmd")
    al = sub.add_parser("all", help="scan, write the data, the animation, the MP4 videos and the PNG cards")
    _scan_args(al)
    al.add_argument("--out-dir", default=str(OUT))
    al.add_argument("--open", action="store_true", help="open the animation in the default browser")
    al.add_argument("--no-video", action="store_true", help="skip the MP4 videos and PNG cards")
    al.add_argument("--name", help="a name drawn on the cards (not stored in wrapped.json)")
    ck = sub.add_parser("check", help="before scanning: say what will work here (folders, browser, sandbox)")
    ck.add_argument("--home", help="folder to check instead of your home folder (tests)")
    c = sub.add_parser("collect", help="scan this machine and write out/wrapped.json")
    _scan_args(c)
    c.add_argument("--out", default=str(OUT / "wrapped.json"))
    v = sub.add_parser("validate", help="check a wrapped.json")
    v.add_argument("file", nargs="?", default=str(OUT / "wrapped.json"))
    r = sub.add_parser("render", help="write the HTML from a validated wrapped.json")
    r.add_argument("file", nargs="?", default=str(OUT / "wrapped.json"))
    r.add_argument("--open", action="store_true", help="open it in the default browser")
    vd = sub.add_parser("video", help="save the animation as MP4 (9:16, 4:5, 1:1) with a local Chrome")
    vd.add_argument("file", nargs="?", default=str(OUT / "local-ai-wrapped-2026.html"))
    vd.add_argument("--format", action="append", choices=["9x16", "4x5", "1x1"],
                    help="only this format (repeatable); default: all three")
    vd.add_argument("--name", help="a name drawn on the video")
    k = sub.add_parser("cards", help="save the end card as 1:1, 4:5 and 9:16 PNG with a local Chrome")
    k.add_argument("file", nargs="?", default=str(OUT / "local-ai-wrapped-2026.html"))
    k.add_argument("--name", help="a name drawn on the cards")
    args = ap.parse_args(argv)
    name = (getattr(args, "name", None) or "").strip() or None
    if not _check_name(name):
        return 2

    if args.cmd == "all":
        data, home = _scan(args)
        if data is None:
            return 2
        out_dir = Path(args.out_dir)
        write_json(data, out_dir / "wrapped.json")
        html = render(data, out_dir / "local-ai-wrapped-2026.html")
        _report(data, home, args.show)
        made = [out_dir / "wrapped.json", html]
        opened = open_file(html) if args.open else False
        if not args.no_video:
            made += videos(html, name=name) + cards(html, name=name)
        print("\nWrote:")
        for m in sorted(made, key=lambda x: (x.suffix != ".mp4", x.suffix != ".png", str(x))):
            print("  " + str(m))
        print("\nMade on this machine, nothing uploaded. " + NO_NUMBERS)
        if not sys.stdout.isatty():
            import shlex
            rerun = None
            if in_agent_sandbox() and not args.no_video:
                rerun = "python3 wrapped.py " + shlex.join(a for a in (argv if argv is not None else sys.argv[1:]))
            _agent_message(data, home, made, opened, not args.no_video, rerun)
        return 0

    if args.cmd == "check":
        return preflight(Path(args.home).expanduser().resolve() if args.home else Path.home())

    if args.cmd == "collect":
        data, home = _scan(args)
        if data is None:
            return 2
        out = Path(args.out)
        write_json(data, out)
        _report(data, home, args.show)
        print("\nWrote %s. The script read counters on this machine and uploaded nothing. %s" % (out, NO_NUMBERS))
        return 0

    if args.cmd == "validate":
        data, raw = load_json(Path(args.file))
        errs = validate(data, raw)
        if errs:
            print("INVALID")
            for e in errs:
                print("  " + e)
            return 2
        print("OK: %s matches %s. No string looks like a path, email, URL, key, host, or this "
              "machine's user or git name." % (args.file, SCHEMA_ID))
        return 0

    if args.cmd == "render":
        data, raw = load_json(Path(args.file))
        errs = validate(data, raw)
        if errs:
            print("Refusing to render, the data is not valid:")
            for e in errs:
                print("  " + e)
            return 2
        out = render(data, Path(args.file).resolve().parent / "local-ai-wrapped-2026.html")
        print("Wrote %s" % out)
        if args.open:
            open_file(out)
        return 0

    if args.cmd == "video":
        made = videos(Path(args.file), tuple(args.format or ("9x16", "4x5", "1x1")), name=name)
        for m in made:
            print("Wrote %s" % m)
        return 0 if made else 1

    if args.cmd == "cards":
        made = cards(Path(args.file), name=name)
        for m in made:
            print("Wrote %s" % m)
        return 0 if made else 1

    ap.print_help()
    return 1


def _main_safe():
    try:
        return main()
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # a traceback would print absolute paths into the agent's context
        if os.environ.get("WRAPPED_DEBUG"):
            raise
        log("Error: %s. Nothing was written. Rerun with WRAPPED_DEBUG=1 to see details." % e.__class__.__name__)
        return 1


if __name__ == "__main__":
    sys.exit(_main_safe())
