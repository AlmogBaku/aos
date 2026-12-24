"""One adaptation: the prompt, the harness call, and the edits it answers with.

The harness gets the text of one staged unit and the user's statements on stdin, and has no
reason to touch a file: it answers with exact replacements and the tool applies them, to `*.md`
bodies only. All of a unit's edits apply or none does."""

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from .constants import ONE_SHOT_KEY
from .errors import Exit, fail
from .mechanical import Package, split
from .sheets import load_sheet

TIMEOUT = 300
PROMPT = """You personalize one skill or agent for its user. Below are its files and the user's own \
statements about how this capability should behave.

Work each statement into the instructions it changes, and nothing else:
- Skip a statement that these files do not act on, that the text already says, or that only \
concerns how other parts are set up (channels, schedules, configuration files, credentials). A \
command, account or tool these instructions use is not setup: name it where they use it. Nor is a \
rule about something these instructions decide, even when a configuration file could hold it too.
- Where a statement contradicts the text, change the text, so the file never says both.
- Keep exact values, names, commands and quoted texts from the statements exactly as written.
- Where a statement names one of the skills or agents listed below by its short name, write its \
installed name.
- Do not reword, reorder or tidy anything a statement does not touch.
- Leave nothing out in silence: every sentence or rule you skip, also half of a statement, goes \
in "skipped" with the reason.

Answer with one JSON object and nothing else:
{"edits": [{"file": "<path>", "old": "<text that occurs exactly once in that file>", "new": \
"<its replacement>"}], "skipped": ["<the statement>: <why>"]}
To insert, repeat a short piece of the neighbouring text in "old" and "new". No change needed: \
"edits": [].
"""


class Unusable(Exception):
    """The harness failed, or answered with something that cannot be applied."""


def one_shot(home: Path, cap_dir: Path) -> tuple[list[str], dict]:
    """(command, environment) of the harness's one-shot call."""
    sheet, mapping = load_sheet(home, cap_dir, None, "adapt runs the harness")
    row = mapping.get("one_shot") or {}
    command = shlex.split(str(row.get(ONE_SHOT_KEY) or ""))
    if not command:
        fail(Exit.ADAPT_FAILED, f"{sheet}: mapping.one_shot has no `{ONE_SHOT_KEY}` — weave the "
                                f"MOD.md statements into the staged *.md bodies by hand")
    cli = shutil.which(command[0])
    if cli is None:
        fail(Exit.ADAPT_FAILED, f"{command[0]} is not on PATH — weave the MOD.md statements into "
                                f"the staged *.md bodies by hand")
    env = dict(os.environ)
    # The caller may itself be a session of this harness; its identity is not the call's.
    for pattern in (mapping.get("session") or {}).get("scrub_env") or []:
        for key in [k for k in env if k == pattern
                    or (pattern.endswith("*") and k.startswith(pattern[:-1]))]:
            del env[key]
    return [cli, *command[1:]], env


def _bodies(unit: Path) -> dict[str, tuple[str, str]]:
    return {p.relative_to(unit).as_posix(): split(p) for p in sorted(unit.rglob("*.md"))
            if "templates" not in p.relative_to(unit).parts[:-1]}


def _answer(command: list[str], env: dict, prompt: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="aos-cap-") as empty:   # no project files to read
        try:
            p = subprocess.run(command, input=prompt, capture_output=True, text=True,
                               timeout=TIMEOUT, env=env, cwd=empty)
        except subprocess.TimeoutExpired:
            raise Unusable(f"no answer in {TIMEOUT} s")
        except OSError as e:
            raise Unusable(f"cannot run {command[0]}: {e.strerror}")
    if p.returncode != 0:
        raise Unusable(f"exit {p.returncode}: {p.stderr.strip()[-400:]}")
    decoder, at = json.JSONDecoder(), p.stdout.find("{")
    while at != -1:
        try:
            found, _ = decoder.raw_decode(p.stdout, at)
        except ValueError:
            found = None
        if isinstance(found, dict) and isinstance(found.get("edits"), list):
            return found
        at = p.stdout.find("{", at + 1)
    raise Unusable("the answer holds no {\"edits\": [...]} object")


def adapt_unit(package: Package, unit: str, staged: Path, command: list[str], env: dict
               ) -> tuple[int, list[str]]:
    """Weave the MOD.md statements into `staged`; (edits applied, statements skipped). Asks once more
    when an answer cannot be applied, then raises Unusable with `staged` unchanged."""
    files = _bodies(staged)
    names = [f"{Path(src).name} -> {installed or u.split('/')[1]}"
             for u, (src, installed) in sorted(package.units.items())]
    prompt = (PROMPT + "\n# Installed names\n\n" + "\n".join(names)
              + "\n\n# The user's statements\n\n" + package.mod.body + "\n\n# The files\n"
              + "".join(f'\n<file path="{f}">\n{body}</file>\n' for f, (_, body) in files.items()))
    problem = Unusable("")
    for _ in range(2):
        try:
            answer = _answer(command, env, prompt)
            edits, skipped = answer["edits"], answer.get("skipped")
            new = {f: body for f, (_, body) in files.items()}
            for e in edits:
                f, old, to = (e.get(k) for k in ("file", "old", "new")) if isinstance(e, dict) else (None,) * 3
                if f not in new or not isinstance(old, str) or not isinstance(to, str):
                    raise Unusable(f"an edit names no file of this unit, or no text: {str(e)[:200]}")
                if not old or new[f].count(old) != 1:
                    raise Unusable(f"{f}: the text to replace is not there exactly once: {old[:200]!r}")
                new[f] = new[f].replace(old, to)
        except Unusable as e:
            problem = e
            continue
        for f, body in new.items():
            if body != files[f][1]:
                (staged / f).write_text(files[f][0] + body)
        return len(edits), [str(s) for s in skipped] if isinstance(skipped, list) else []
    raise problem
