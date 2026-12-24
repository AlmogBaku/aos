#!/usr/bin/env python3
"""Copy a rendered tree into a golden snapshot, normalizing run-varying values so
the committed diff shows only meaningful changes.

Usage: python -m aos_lint.golden.normalize <src-dir> <dest-dir>
"""

import json
import os
import re
import sys
from pathlib import Path

import yaml

from ..constants import ORIGIN_FRONTMATTER_PATH
from ..repo import REPO_ROOT


class _NoStamp:
    """Stands in for JS `undefined`: "there is no stamp", as distinct from a stamp whose value
    is empty or null. Both callers must test for THIS object, so `has_stamp()` below is the
    only supported test — an `is _SENTINEL` against a locally-defined `object()` compares two
    different objects and silently answers "stamped" for every file. That exact mistake made
    the ported golden/origin-tag check pass on a snapshot with the stamp cut out of it."""

    def __repr__(self):
        return "<no origin stamp>"


NO_STAMP = _NoStamp()


def has_stamp(value) -> bool:
    """Is this `origin_stamp()` result a stamp at all? The one supported test."""
    return value is not NO_STAMP


# The install-time provenance stamp, read as structured frontmatter. Both golden scripts used
# `.includes('x-aos-origin:')`, which matched the string anywhere in the file — including in a
# skill whose prose merely discussed provenance. Now that the stamp is nested inside the spec's
# `metadata` hatch there is no line to match at all, so this has to parse.
def origin_stamp(skill_md):
    try:
        text = Path(skill_md).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return NO_STAMP
    if not text.startswith("---\n"):
        return NO_STAMP
    end = text.find("\n---", 3)
    if end == -1:
        return NO_STAMP
    try:
        data = yaml.safe_load(text[4:end + 1])
    except yaml.YAMLError:
        return NO_STAMP
    node = data
    for key in ORIGIN_FRONTMATTER_PATH:
        if not isinstance(node, dict) or key not in node:
            return NO_STAMP
        node = node[key]
    return node


SKIP = {
    # harness runtime state: provider/model details are run-varying and private
    "config.yaml", "profile.yaml",
    # harness-owned skill-store metadata + caches (megabytes of run-varying JSON)
    ".hub", "index-cache", ".bundled_manifest",
    "node_modules", ".git", "sessions", "logs", "memories", "state.db",
    "audio_cache", "cache", ".env", "auth.json", "state-snapshots", "bin",
    # Harness runtime state inside a profile. `home` is the agent's own sandbox HOME
    # (npm/node caches — megabytes, and it carries absolute developer paths a snapshot
    # must never commit); `lsp` is language-server state. Neither is ever an aos artifact.
    # NOTE: SKIP matches on basename, so these two names are also unusable as source dir
    # names anywhere in a snapshotted tree. Acceptable for harness runtime state; do not
    # add a name a capability might legitimately ship (`skills`, `reference`, `templates`).
    "home", "lsp",
    # The household's kit clone. It is upstream's own tree, not anything an install produced —
    # recording it would snapshot this repo inside itself (2.7MB, including the lint selftest's
    # PLANTED violations, which then fail the linter on the copy). What the snapshot must prove
    # about upstream is that renders point INTO rendered/, which the links and lockfile already
    # say. (`rendered/` itself IS recorded: it is what the install produced. Its `.staging/`
    # is deliberately not skipped — check.py fails a non-empty one, an abandoned gate.) Excluded deliberately, and the pre-2026-07-29 snapshots did the same.
    "upstream",
    # …and the vendor clone, for the same reason plus one: it is a THIRD PARTY's repo, cloned by
    # reference and never rendered (§2.1), so it is neither ours to commit nor ours to normalize
    # — and Anthropic's own example code carries token-shaped strings that trip this kit's
    # secret scanner on the copy. What an install must prove about vendor/ is that it recorded
    # a link into it, which the lockfile says.
    "vendor",
    # Harness-written marker/notice files: presence depends on the build and the model in
    # use, not on anything an install did.
    ".no-bundled-skills", ".codex_gpt55_autoraise_notice",
    "executions.db", ".jobs.lock", "auth.lock", "state.db-shm", "state.db-wal",
    ".skills_prompt_snapshot.json", ".update_check", "context_length_cache.yaml",
    "verification_evidence.db", "models_dev_cache.json",
    # Hermes 0.21's per-profile runtime state: the cron ticker's liveness stamps and plugin /
    # model-cache bookkeeping — written by every tick or start, never by an install. `backups`
    # holds Hermes's own `config.yaml.good.<ts>` copies: run-varying AND private (provider
    # details), and the `.good.<ts>` suffix escapes the `config.yaml` rule above, so it has to
    # be dropped as a directory.
    "ticker_heartbeat", "ticker_last_success", ".tick.lock", "plugin-update-checks",
    "models_dev_cache.etag", "backups",
    # …and its plugin/source bookkeeping: `source-checks/<install-id>.json` (the Hermes
    # checkout's identity, absolute paths included) and the MCP discovery lock.
    "source-checks", ".mcp-discovery.lock",
    # Hermes 0.22's per-profile runtime state: the `.env` writer's lock, the projects index
    # (SQLite) and the provider model-list cache — written at start, never by an install.
    ".env.lock", "projects.db", "provider_models_cache.json",
    # Hermes 0.23's per-profile runtime state: the gateway's lock (a pid and absolute home
    # paths, which the privacy gate refuses), the live-session index and its lock, and the
    # context-length cache's lock — written by a running gateway, never by an install.
    "gateway.lock", "active_sessions.json", "active_sessions.lock",
    "context_length_cache.yaml.lock",
    # Hermes 0.23's newer runtime entries: the telemetry opt-in state, the pty terminal
    # sessions, the curator's backups, and the chat input history (it holds the typed prompts).
    "telemetry", "terminal-sessions", ".curator_backups", ".hermes_history",
    "provider_models_cache.json.lock",
}
# Hermes's per-profile plugin store, named by the marker it keeps. One in an `aos-*` profile
# means the profile inherited a plugin (a memory provider, say) that could reach somebody's
# real store at runtime — PROTOCOL step 2 sets config from an allowlist so it never does.
# Normalize fails rather than prune: pruning would also hide a plugin an install wrote.
PLUGIN_STORE_MARKER = ".install-metadata.json"
DEFAULT_PLUGINS = {"hermes-mobile-app-connector"}
# Directories dropped only under a given parent, for names too generic for SKIP's basename
# match (a capability may well ship an `output/`). `cron/output/<job-id>/<ts>.md` is the
# harness's per-run job log: a sync tick that fired before the snapshot writes one, and
# nothing an install decided is in it.
SKIP_UNDER = {("cron", "output"),
              # Hermes 0.23: `runtime/bot_live_delivery/` holds only the delivery lock.
              ("runtime", "bot_live_delivery")}
# Lock files named by a hash or by whichever maintenance task ran, so no fixed basename can
# list them: the cron ticker's per-fire claim (`cron/.fire-<hash>.lock`, left by every job
# that fired) and Hermes's `state.db.<task>.lock` (fts_rebuild, quarantine, auto-maintenance…).
SKIP_FILE = re.compile(r"^(\.fire-[0-9a-f]+|state\.db\.[\w-]+)\.lock$")
# A known trailing suffix (e.g. `.sh.unused`, left when a harness renames a script)
# must still normalize — otherwise absolute developer paths land in a committed
# snapshot. Deliberately an allowlist: `.json.gz` must NOT be read as text.
TEXT = re.compile(r"\.(md|ya?ml|json|txt|sh|tmpl)(\.(unused|bak|orig|old|disabled))?$")

HOME = os.environ.get("HOME") or "/home/user"
# The kit checkout this tooling lives in. A run's paths into the sandbox (`<KIT>/tests/.sandbox/…`)
# would otherwise record wherever the checkout happened to be.
KIT = str(REPO_ROOT)

_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SHA256 = re.compile(r"\b[0-9a-f]{64}\b")
_ID = re.compile(r"\b[0-9a-f]{12}\b")
# A synthesized principal is `<user>@<host>.local`, built from getpass.getuser() and
# socket.gethostname() — two facts about whoever ran the e2e and none about the install. kb
# synthesized one until it stopped guessing identities; it reached a committed snapshot once,
# because $HOME was the only thing normalized here, and the shape is still scrubbed.
#
# Matched by SHAPE rather than by substituting $USER: a username is often an ordinary word
# (`dana`, `user`, `home`), and a bare \buser\b replace corrupts unrelated prose and
# `home/.local/share/uv` paths. The shape carries no literal, so this rule is identical on
# every machine — which is what makes a snapshot portable rather than merely scrubbed.
_PRINCIPAL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.local\b")
# An agent session/run uuid. MUST run before _ID, whose 12-hex pattern otherwise eats the
# uuid's last group and leaves the first four in place — a partial redaction that still
# identifies the run.
_SESSION = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
# The numeric uid of whoever ran the e2e: Hermes 0.23 stamps it into every cron job's
# `origin.user_id` (`uid:1002`). A fact about the machine, none about the install.
_UID = re.compile(r"\buid:\d+\b")


def normalize_text(text: str) -> str:
    # The kit root before $HOME: the checkout usually sits inside $HOME, and collapsing $HOME
    # first would leave `<HOME>/…/aos` instead of `<KIT>`.
    text = text.replace(KIT, "<KIT>")
    # $HOME next, always. A username usually appears INSIDE $HOME, so any rule naming the
    # user has to run after the path collapse or it rewrites the path's interior and the
    # $HOME replace then no longer matches (`/home/<USER>/.hermes`, with $HOME dead). The
    # rules below are shape-based and so are order-independent against HOME today; the
    # ordering is kept because the next user-derived rule added here will not be.
    text = text.replace(HOME, "<HOME>")
    text = _PRINCIPAL.sub("<PRINCIPAL>", text)
    text = _UID.sub("uid:<UID>", text)
    text = _TIMESTAMP.sub("<TIMESTAMP>", text)
    text = _DATE.sub("<DATE>", text)
    text = _SHA256.sub("<SHA256>", text)
    text = _SESSION.sub("<SESSION-ID>", text)  # before _ID — see above
    return _ID.sub("<ID>", text)


def _scrub(o):
    """provider/model snapshots are run-varying and private — scrub before committing."""
    if isinstance(o, list):
        for item in o:
            _scrub(item)
    elif isinstance(o, dict):
        for k in list(o):
            if k in ("provider_snapshot", "model_snapshot"):
                o[k] = None
            else:
                _scrub(o[k])


class InheritedPlugin(Exception):
    """A plugin store in a profile under test — refused, never pruned."""


def normalize_tree(s, d) -> None:
    """The `copy` of normalize.mjs, by its exported name."""
    s, d = Path(s), Path(d)
    if s.is_dir():
        if s.name in SKIP or (s.parent.name, s.name) in SKIP_UNDER:
            return
        if s.name == "plugins" and (s / PLUGIN_STORE_MARKER).exists():
            # A fresh profile ships the harness's own default connector: run-varying, not ours.
            if {c.name for c in s.iterdir() if c.is_dir()} <= DEFAULT_PLUGINS:
                return
            raise InheritedPlugin(f"plugin store in {s}: the profile inherited a plugin — set its "
                                  f"config from the allowlist (PROTOCOL step 2), then re-run")
        d.mkdir(parents=True, exist_ok=True)
        # A skills/ dir with a .bundled_manifest is a harness-managed skill store:
        # snapshot ONLY what the INSTALL materialized (top-level dirs whose SKILL.md
        # carries the origin stamp) — bundled harness content and the store's own metadata
        # (.bundled_manifest, .hub) are run-varying noise.
        if (s / ".bundled_manifest").exists():
            for name in _readdir(s):
                child = s / name
                if not child.is_dir():
                    continue
                if name == ".hub":
                    continue
                skill_md = child / "SKILL.md"
                if skill_md.exists() and has_stamp(origin_stamp(skill_md)):
                    normalize_tree(child, d / name)
            return
        for name in _readdir(s):
            normalize_tree(s / name, d / name)
        # An empty directory is noise in the committed diff — the harness creates a dozen
        # of them per profile, and none of them is something an install wrote.
        if not _readdir(d):
            d.rmdir()
    else:
        if s.name in SKIP or SKIP_FILE.match(s.name):
            return
        d.parent.mkdir(parents=True, exist_ok=True)
        if TEXT.search(s.name):
            text = s.read_text(encoding="utf-8")
            if s.name.endswith(".json"):
                try:
                    parsed = json.loads(text)
                    _scrub(parsed)
                    # JSON.stringify(x, undefined, 2): 2-space indent, `": "` separator, and
                    # no trailing newline. `ensure_ascii=False` because JS emits the character,
                    # not a \uXXXX escape — and the snapshots carry em dashes.
                    text = json.dumps(parsed, indent=2, ensure_ascii=False)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass
            d.write_text(normalize_text(text), encoding="utf-8")
        elif s.stat().st_size < 64 * 1024:
            d.write_bytes(s.read_bytes())


def _readdir(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir())


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        print("usage: normalize.py <src-dir> <dest-dir>", file=sys.stderr)
        return 1
    src, dest = args[0], args[1]
    if not Path(src).exists():
        print(f"source {src} does not exist", file=sys.stderr)
        return 1
    try:
        normalize_tree(src, dest)
    except InheritedPlugin as e:
        print(f"normalize: {e}", file=sys.stderr)
        return 2
    print(f"normalized {src} -> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
