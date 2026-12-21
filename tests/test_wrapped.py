#!/usr/bin/env python3
"""Tests: golden values on the fixture home, no leak, no number in the output, no program run,
validator rejects, no network.

    python3 -m unittest discover -s tests -v
"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import make_fixtures  # noqa: E402
import wrapped  # noqa: E402


def dig(d, dotted):
    for k in dotted.split("."):
        d = d[k]
    return d


class FixtureRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name) / "home"
        make_fixtures.build(cls.home)
        cls.out = Path(cls.tmp.name) / "out"
        # A git that leaves a mark if anything ever runs it: the scan must never call git.
        fake_bin = Path(cls.tmp.name) / "bin"
        fake_bin.mkdir()
        cls.marker = Path(cls.tmp.name) / "GIT-WAS-RUN"
        (fake_bin / "git").write_text("#!/bin/sh\ntouch '%s'\nexit 1\n" % cls.marker)
        (fake_bin / "git").chmod(0o755)
        # An agent's shell often carries these (OpenCode sets XDG_DATA_HOME, Codex CODEX_HOME). A --home
        # scan must ignore them, or it reads the agent's own sessions instead of the folder it was given.
        env = dict(os.environ, XDG_DATA_HOME=cls.tmp.name, CODEX_HOME=cls.tmp.name,
                   CLAUDE_CONFIG_DIR=cls.tmp.name, OLLAMA_MODELS=cls.tmp.name, HF_HUB_CACHE=cls.tmp.name,
                   PATH=str(fake_bin) + os.pathsep + os.environ.get("PATH", ""), WRAPPED_NO_OPEN="1")
        r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "all", "--no-video", "--home", str(cls.home),
                            "--today", "2026-12-17", "--out-dir", str(cls.out)],
                           capture_output=True, text=True, env=env, timeout=180)
        cls.stdout = r.stdout + r.stderr
        assert r.returncode == 0, cls.stdout
        cls.raw = (cls.out / "wrapped.json").read_text()
        cls.data = json.loads(cls.raw)
        cls.html = (cls.out / "local-ai-wrapped-2026.html").read_text()
        r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "collect", "--show", "--home", str(cls.home),
                            "--today", "2026-12-17", "--out", str(cls.out / "shown.json")],
                           capture_output=True, text=True, env=env, timeout=180)
        cls.shown = r.stdout + r.stderr
        assert r.returncode == 0, cls.shown

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_golden_values(self):
        for key, want in make_fixtures.EXPECTED.items():
            self.assertEqual(dig(self.data, key), want, key)

    def test_output_shows_no_number(self):
        # What an agent reads: card coverage and file paths, never the user's numbers.
        self.assertIn("Cards with data: 5 of 5.", self.stdout)
        out = self.stdout.replace("Cards with data: 5 of 5.", "")
        for v in ("27.4", "5,000", "5000", "runtime-hopper", "Runtime Hopper", "Llama", "QVAC Psy"):
            self.assertNotIn(v, out, v)
        self.assertIsNone(re.search(r"(?<![\w/.-])(9|12|4)(?![\w/.-])", out), "a count reached the output")
        # --show is for the user's own terminal, and does print them.
        self.assertIn("27.4 GB", self.shown)
        self.assertIn("runtime-hopper", self.shown)

    def test_message_for_the_agent(self):
        # The script writes the agent's last message itself, between two dashed lines: paths, card count,
        # gaps, no number. Small local models relay it instead of opening out/ to write their own.
        self.assertIn("FOR THE AGENT", self.stdout)
        msg = self.stdout.split("-" * 72)[1]
        self.assertIn("Your Local AI Wrapped 2026 is ready.", msg)
        self.assertIn("Cards with data: 5 of 5.", msg)
        self.assertIn(str(self.out / "local-ai-wrapped-2026.html"), msg)
        self.assertIn("uploaded nothing", msg)
        self.assertNotIn("could not be made", msg)  # --no-video was asked for: nothing failed

    def test_no_program_ran(self):
        self.assertFalse(self.marker.exists(), "the scan ran git")

    def test_valid(self):
        self.assertEqual(wrapped.validate(self.data, self.raw), [])

    def test_no_canary_in_json_html_or_terminal(self):
        home = str(self.home)
        data_slot = re.search(r'<script id="wrapped-data" type="application/json">(.*?)</script>', self.html, re.S)
        self.assertIsNotNone(data_slot)
        for c in make_fixtures.CANARIES + [home, "/Users/", "fixture"]:
            self.assertNotIn(c, self.raw, "leak in wrapped.json: %s" % c)
            self.assertNotIn(c, data_slot.group(1), "leak in rendered data: %s" % c)
        for c in make_fixtures.CANARIES:
            self.assertNotIn(c, self.html, "leak in rendered HTML: %s" % c)
            self.assertNotIn(c, self.stdout, "leak in terminal output: %s" % c)
            self.assertNotIn(c, self.shown, "leak in --show output: %s" % c)

    def test_only_known_strings(self):
        allowed = set(wrapped.FAMILY_NAMES + wrapped.RUNTIMES + wrapped.TOOLS + wrapped.ENGINE_NAMES +
                      wrapped.PERSONAS + wrapped.SOURCES + [wrapped.SCHEMA_ID, wrapped.VERSION, "2026-12-17"])

        def walk(n):
            if isinstance(n, dict):
                for v in n.values():
                    yield from walk(v)
            elif isinstance(n, list):
                for v in n:
                    yield from walk(v)
            elif isinstance(n, str):
                yield n

        for s in walk(self.data):
            self.assertIn(s, allowed)

    def test_bad_name_is_refused(self):
        for bad in ("~/code/acme", "a@b.co", "https://x.io", "x" * 30, "../etc", "Ada\x1b]52;c;x"):
            r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "cards", "--name", bad, "/nonexistent.html"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, bad)
        self.assertEqual(wrapped._name_hash("Zoë O'Neil+1"), "&name=Zo%C3%AB%20O%27Neil%2B1")


class Validator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = json.loads((ROOT / "examples" / "fixture-wrapped.json").read_text())

    def bad(self, mutate):
        d = copy.deepcopy(self.base)
        mutate(d)
        return wrapped.validate(d)

    def test_base_is_valid(self):
        self.assertEqual(wrapped.validate(self.base), [])

    def test_rejects(self):
        cases = {
            "unknown field": lambda d: d.update(notes="hello"),
            "a name": lambda d: d.update(display_name="Ada"),
            "unknown family": lambda d: d["local_models"]["families"].append({"name": "ClientModelX", "count": 1}),
            "extra in family": lambda d: d["local_models"]["families"][0].update(path="/Users/ada"),
            "unknown runtime": lambda d: d["local_models"]["runtimes"].append("acme-server"),
            "unknown tool": lambda d: d["local_inference"]["tools"].append("cursor"),
            "negative count": lambda d: d["local_models"].update(count=-1),
            "string count": lambda d: d["local_models"].update(count="1000"),
            "weekly length": lambda d: d["rhythm"].update(weekly=[1, 2]),
            "wrong schema": lambda d: d.update(schema="local-ai-wrapped/1"),
            "not a number": lambda d: d["local_models"].update(gb=float("nan")),
            "old cloud card": lambda d: d.update(agents={"measured": True}),
            "unknown persona": lambda d: d.update(persona="agent-orchestrator"),
        }
        for label, fn in cases.items():
            self.assertTrue(self.bad(fn), "validator accepted: %s" % label)

    def test_errors_never_echo_a_value(self):
        errs = self.bad(lambda d: d["local_models"]["runtimes"].append("secret-host-CANARY"))
        self.assertTrue(errs)
        self.assertNotIn("CANARY", " ".join(errs))


class EdgeHomes(unittest.TestCase):
    def test_ollama_cloud_and_duplicate_tags(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            man = home / ".ollama" / "models" / "manifests" / "registry.ollama.ai" / "library"
            layer = {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:x", "size": 3 * 1024 ** 3}
            for tag in ("latest", "3b"):  # two tags, one model
                (man / "llama3.2").mkdir(parents=True, exist_ok=True)
                (man / "llama3.2" / tag).write_text(json.dumps({"layers": [layer]}))
            (man / "gpt-oss").mkdir(parents=True)
            (man / "gpt-oss" / "120b-cloud").write_text(json.dumps({"layers": [
                {"mediaType": "application/vnd.docker.container.image.v1+json", "digest": "sha256:c", "size": 400}]}))
            (home / ".ollama" / "logs").mkdir(parents=True)
            (home / ".ollama" / "logs" / "server.log").write_text(
                '[GIN] 2026/04/01 - 10:00:00 | 200 |  1.2s | 127.0.0.1 | POST     "/api/chat"\n')
            data = wrapped.collect(home, 2026, wrapped.dt.date(2026, 12, 17))
            self.assertEqual(data["local_models"]["count"], 1)
            self.assertNotIn("GPT-OSS", [f["name"] for f in data["local_models"]["families"]])
            self.assertEqual(data["local_inference"]["requests"], 0)

    def test_claude_code_through_a_local_gateway(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            (home / ".claude" / "projects" / "p").mkdir(parents=True)
            (home / ".claude" / "settings.json").write_text(json.dumps(
                {"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:11435"}}))
            rows = [{"type": "assistant", "timestamp": "2026-06-01T10:00:00.000Z",
                     "message": {"model": "qwen3-coder", "usage": {"input_tokens": 300, "output_tokens": 700}}}]
            (home / ".claude" / "projects" / "p" / "a.jsonl").write_text(json.dumps(rows[0]) + "\n")
            cloud = dict(rows[0], message={"model": "claude-opus-5-5", "usage": {"input_tokens": 1, "output_tokens": 1}})
            (home / ".claude" / "projects" / "p" / "b.jsonl").write_text(json.dumps(cloud) + "\n")
            data = wrapped.collect(home, 2026, wrapped.dt.date(2026, 12, 17))
            self.assertEqual(data["local_inference"]["sessions"], 1)
            self.assertEqual(data["kept_local"]["tokens"], 1000)
            self.assertEqual(data["local_inference"]["tools"], ["claude-code"])

    def test_codex_sqlite_state_and_profile(self):
        # Newer Codex moves its sessions into state_N.sqlite and deletes the JSONL files; the local
        # provider can be defined in a profile layer (qvac.config.toml, used with codex -p qvac).
        import sqlite3
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            cx = home / ".codex"
            (cx / "sessions" / "2026" / "06" / "01").mkdir(parents=True)
            (cx / "config.toml").write_text('model = "gpt-6.1-sol"\n')
            (cx / "qvac.config.toml").write_text(
                'model_provider = "qvac"\n[model_providers.qvac]\nbase_url = "http://127.0.0.1:11435/v1"\n')
            con = sqlite3.connect(str(cx / "state_5.sqlite"))
            con.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, created_at INTEGER, "
                        "updated_at INTEGER, model_provider TEXT, title TEXT, tokens_used INTEGER, model TEXT, "
                        "first_user_message TEXT)")
            jun = int(wrapped.dt.datetime(2026, 6, 1, 10).timestamp())
            dup = "01a29766-0bd7-7ba3-87f0-9298c745af79"
            con.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?)", [
                (dup, "", jun, jun + 600, "qvac", "Patient record 4471", 1500, "qwen9b", "hunter2-CANARY"),
                ("01a29766-0000-7000-8000-000000000002", "", jun, jun, "qvac", "t", 500, "qwen9b", "x"),
                ("01a29766-0000-7000-8000-000000000003", "", jun, jun, "openai", "t", 9999, "gpt-6.1-sol", "x"),
                ("01a29766-0000-7000-8000-000000000004", "", jun - 400 * 86400, jun - 400 * 86400, "qvac", "t", 777,
                 "qwen9b", "x"),
            ])
            con.commit()
            con.close()
            # The same session still as a JSONL file: counted once.
            row = {"timestamp": "2026-06-01T10:00:00.000Z", "type": "session_meta", "payload": {"model_provider": "qvac"}}
            (cx / "sessions" / "2026" / "06" / "01" / ("rollout-2026-06-01T10-00-00-%s.jsonl" % dup)).write_text(
                json.dumps(row) + "\n")
            data = wrapped.collect(home, 2026, wrapped.dt.date(2026, 12, 17))
            self.assertEqual(data["local_inference"]["sessions"], 2)
            self.assertEqual(data["kept_local"]["tokens"], 2000)
            self.assertEqual(data["local_inference"]["tools"], ["codex"])
            raw = json.dumps(data)
            self.assertNotIn("Patient record", raw)
            self.assertNotIn("hunter2", raw)
            self.assertEqual(sorted(x.name for x in cx.iterdir()),
                             ["config.toml", "qvac.config.toml", "sessions", "state_5.sqlite"])  # nothing written there

    def test_unreadable_folder_does_not_crash(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            locked = home / ".ollama"
            (locked / "models").mkdir(parents=True)
            locked.chmod(0)
            try:
                data = wrapped.collect(home, 2026, wrapped.dt.date(2026, 12, 17))
                self.assertEqual(wrapped.validate(data), [])
            finally:
                locked.chmod(0o755)

    def test_family_loyalist(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            for n in ("qwen3-8b.gguf", "qwen3-4b.gguf", "qwq-32b.gguf", "gemma-3-4b.gguf"):
                p = home / ".lmstudio" / "models" / n
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, "wb") as f:
                    f.truncate(30 * 1024 ** 2)
            data = wrapped.collect(home, 2026, wrapped.dt.date(2026, 12, 17))
            self.assertEqual(data["persona"], "family-loyalist")
            self.assertEqual(data["local_models"]["families"][0], {"name": "Qwen", "count": 3})


class Sandbox(unittest.TestCase):
    def test_cards_skip_in_agent_sandbox(self):
        # Inside Codex's sandbox a browser aborts and macOS shows a crash dialog: never launch one there.
        r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "cards", "/nonexistent.html"],
                           capture_output=True, text=True, env=dict(os.environ, CODEX_SANDBOX="seatbelt"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("Skipped", r.stderr)

    def test_check_says_what_will_work(self):
        # Before any scan: folders readable or not, browser or sandbox, a verdict. No number from the data.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            make_fixtures.build(home)
            (home / ".lmstudio").chmod(0)
            try:
                env = dict(os.environ, CODEX_SANDBOX="seatbelt")
                r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "check", "--home", str(home)],
                                   capture_output=True, text=True, env=env, timeout=60)
            finally:
                (home / ".lmstudio").chmod(0o755)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("QVAC data: readable", r.stdout)
            self.assertIn("LM Studio: refused by the agent's sandbox", r.stdout)
            self.assertIn("inside an agent sandbox", r.stdout)
            self.assertIn("Verdict: ready, 5 of 7 places readable. 1 refused", r.stdout)
            for c in make_fixtures.CANARIES:
                self.assertNotIn(c, r.stdout)

    def test_message_hands_over_the_command(self):
        # No video inside a sandbox: the message for the agent gives the user the command to run instead.
        with tempfile.TemporaryDirectory() as tmp:
            home, out = Path(tmp) / "home", Path(tmp) / "out"
            make_fixtures.build(home)
            env = dict(os.environ, CODEX_SANDBOX="seatbelt", WRAPPED_NO_OPEN="1")
            r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "all", "--open", "--home", str(home),
                                "--today", "2026-12-17", "--out-dir", str(out)], capture_output=True, text=True,
                               env=env, timeout=180)
            self.assertEqual(r.returncode, 0, r.stderr)
            head, msg = r.stdout.split("-" * 72)[0], r.stdout.split("-" * 72)[1]
            self.assertIn("python3 wrapped.py all --open", msg)
            self.assertIn("could not be made", msg)
            self.assertIn("Save video", msg)
            self.assertNotIn("just opened", msg)
            self.assertNotIn("Videos:", msg)
            # Before the message, the agent is asked to run the same command outside its sandbox, once.
            self.assertIn("outside the sandbox", head)
            self.assertIn("python3 wrapped.py all --open --home", head)
            self.assertIn("Ask for nothing wider", head)


@unittest.skipUnless(wrapped.find_chrome() and os.name != "nt", "needs a local Chrome, Chromium, Edge or Brave")
class Video(unittest.TestCase):
    def test_mp4_is_a_standard_file(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            (out / "wrapped.json").write_text((ROOT / "examples" / "fixture-wrapped.json").read_text())
            r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "render", str(out / "wrapped.json")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = subprocess.run([sys.executable, str(ROOT / "wrapped.py"), "video", "--format", "1x1", "--name", "Ada",
                                str(out / "local-ai-wrapped-2026.html")], capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr)
            mp4 = (out / "local-ai-wrapped-2026-1x1.mp4").read_bytes()
            self.assertEqual(mp4[4:8], b"ftyp")
            self.assertLess(mp4.index(b"moov"), mp4.index(b"mdat"))  # plays before it fully downloads
            self.assertIn(b"avcC", mp4[:20000])
            self.assertGreater(len(mp4), 500000)


class Hygiene(unittest.TestCase):
    def test_no_network_code(self):
        src = (ROOT / "wrapped.py").read_text()
        imports = re.findall(r"^\s*(?:import|from)\s+([A-Za-z_.]+)", src, re.M)
        for mod in imports:
            self.assertNotIn(mod.split(".")[0], {"urllib", "http", "requests", "ftplib", "smtplib",
                                                 "webbrowser", "asyncio", "ssl", "xmlrpc"}, mod)
        uses = set(re.findall(r"socket\.([A-Za-z_]+)", src))
        self.assertEqual(uses, {"gethostname"}, "socket is only used to read the host name")

    def test_only_a_browser_is_ever_started(self):
        # The only programs wrapped.py starts: a local browser for video and cards, and open/xdg-open.
        src = (ROOT / "wrapped.py").read_text()
        self.assertNotRegex(src, r"\[\s*\"git\"")
        self.assertNotIn("os.system", src)
        self.assertNotIn("shell=True", src)

    def test_template_loads_nothing_remote(self):
        html = (ROOT / "template" / "wrapped.html").read_text()
        urls = re.findall(r"https?://[^\s\"'<>)]+", html)
        urls = [u for u in urls if not u.startswith("http://www.w3.org/")]
        self.assertEqual(urls, [], "the template must not reference remote URLs")
        for bad in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "navigator.sendBeacon", "import("):
            self.assertNotIn(bad, html, bad)

    def test_name_rule_matches_in_python_and_page(self):
        js = (ROOT / "template" / "src" / "app.js").read_text()
        m = re.search(r"var NAME_RX = /(.+)/;", js)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).encode().decode("unicode_escape"), wrapped.NAME_RX.pattern)

    def test_no_dashes_or_emoji_in_copy(self):
        for p in [ROOT / "README.md", ROOT / "AGENT.md", ROOT / "PROMPT.md", ROOT / "template" / "src" / "app.js",
                  ROOT / "template" / "src" / "index.html", ROOT / "wrapped.py"]:
            if p.exists():
                t = p.read_text()
                self.assertNotIn("—", t, p)
                self.assertNotIn("–", t, p)


if __name__ == "__main__":
    unittest.main()
