# Instructions for the agent

You are making the user's **Local AI Wrapped 2026**: a short animation of their year with local AI
(the models on their disk, the tokens their local models processed, what they built on QVAC, the
days they used local AI). A script does the counting and a fixed template does the design. You run
one command and relay what it says.

## Hard rules

1. **You never see the user's numbers, and you keep it that way.** `wrapped.py` writes them into
   files and prints only which cards have data and what is missing. Do not open, print, read,
   describe or summarise anything in `out/` (the JSON, the HTML, the PNG or MP4 files), and never
   add `--show`. If your model runs in the cloud, everything you read goes to its provider, and
   the user's local AI stats must stay local.
2. **Nothing leaves this machine.** Do not upload, post, send or fetch anything. The only network
   step allowed is step 0, downloading the three files of the script.
3. **Do not read the user's files yourself** and do not write your own collector. No session logs,
   prompts, code, documents or model folders.
4. **Do not change anything.** Never edit a file in this folder, never estimate a number. A card
   without data stays hidden.

## Steps

**0. Get the script** (skip if `wrapped.py` is already in the current folder). Three files, from
the same place as this one, into a new `local-ai-wrapped` folder: the script, its template and its
schema. No clone, nothing else.

```bash
mkdir -p local-ai-wrapped && cd local-ai-wrapped && curl -fsSL --create-dirs -o wrapped.py https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/wrapped.py -o template/wrapped.html https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/template/wrapped.html -o schema/wrapped.schema.json https://raw.githubusercontent.com/thomasblc/qvac-local-ai-wrapped/main/schema/wrapped.schema.json
```

If your sandbox has no network (Codex), run this one download outside the sandbox once the user
approves it. Run the next commands from the `local-ai-wrapped` folder.

**1. Check what will work.**

```bash
python3 wrapped.py check
```

It scans nothing: it says whether Python, the system, the app folders where local AI leaves
traces, and a browser for the videos are usable here, and ends with a "Verdict" line. Tell the user
that line in one sentence. If it says "not ready", or if `python3` is missing (Python 3.8 or newer
is needed), tell the user why and stop. If the test mode applies, add `--home <folder>`.

**2. Make the Wrapped.**

```bash
python3 wrapped.py all --open
```

It scans the home folder, writes the files to `out/`, opens the animation in the user's browser,
and saves the MP4 videos and PNG cards with a local Chrome, Chromium, Edge or Brave. It takes from a
few seconds to about a minute. If the user gave you a folder to scan instead of their home (test
mode), add `--home <folder> --today <YYYY-MM-DD>`.

If the output says "Skipped videos", your sandbox stopped the browser that makes the videos and
opens the animation. If your tool can run a command outside the sandbox once the user approves it
(in Codex: run it again with escalated permissions), run the same command again that way, once, so
the user gets everything without a terminal. Ask for nothing wider than that one command. If you
cannot, the script's message tells the user how to get the videos.

**3. Send the message it wrote for you.** The output ends with a block that starts with
"FOR THE AGENT" (read it: inside a sandbox it asks you to run the command again first), then a
message between two lines of dashes. That message is your last message to
the user: send it as it is. It already has the file paths, the card count, what is missing and the
command to run if the videos could not be made. Do not add anything about the user's numbers, and
do not open `out/` to check the result: the command already did.

If the output has no such block (an old version, or a terminal), send instead, in this order: the
MP4 paths, the PNG and HTML paths, "Your numbers are in the animation that just opened. I only saw
which cards have data.", "Want your name on it? Type it in the field under the animation, then press
Save video.", the line "Cards with data: N of 5" and every item under "Could not read or find", then
"The script made everything on this machine and uploaded nothing."
