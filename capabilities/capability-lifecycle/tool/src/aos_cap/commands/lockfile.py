"""The seven verbs that own `<aos_home>/.aos/installs.lock.yaml`: `init` creates it,
`record` writes one capability's entry (refusing a link another entry already owns), `rehash` refreshes its hashes after an approved
evolve, `verify` compares it against disk, and `show`/`list`/`remove` read and prune it.

Grouped because they all begin with the same two lines — resolve the household, load the
lockfile — and because the file is a single unit: only `init` may find it absent."""

import json
import os
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer

from ..constants import LOCK_REL
from ..errors import Exit, fail
from ..household import find_home
from ..mechanical import Package, adapted_digests, source_dir
from ..rendered import live_dir, staging_root
from ..lockfile import (
    artifact_path, get_entry, link_agent_of, link_record, link_target, link_target_of, load_lock,
    parse_agent_link, readlink_or_fail, save_lock, sha256,
)

app = typer.Typer()


@app.command("init", help="create an empty lockfile")
def cmd_init(ctx: typer.Context) -> None:
    root = find_home(ctx.obj, require_existing=False)
    path = root / LOCK_REL
    if path.is_file():
        fail(Exit.GENERIC, f"{path} already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    save_lock(root, {"version": 1, "installs": {}})
    print(f"initialized {path}")


@app.command("record", help="write a capability's entry (computes sha256s)")
def cmd_record(
    ctx: typer.Context,
    capability: str,
    version: Annotated[str, typer.Option("--version")],
    artifact: Annotated[Optional[list[str]], typer.Option(
        "--artifact", help="repeatable file path")] = None,
    link: Annotated[Optional[list[str]], typer.Option(
        "--link",
        help="repeatable <agent>=<path>: a harness symlink (target read from the link itself) "
             "made for <agent> — `main` or an installed agent name")] = None,
    uses_link: Annotated[Optional[list[str]], typer.Option(
        "--uses-link",
        help="repeatable <agent>=<path>: a symlink this capability's `uses` created — another "
             "capability's skill linked into <agent>")] = None,
    source_root: Annotated[str, typer.Option(
        "--source-root",
        help="which household root shipped the capability (upstream|personal|vendor)")] = "upstream",
    job: Annotated[Optional[list[str]], typer.Option(
        "--job", help="repeatable cron job id")] = None,
    config_key: Annotated[Optional[list[str]], typer.Option("--config-key")] = None,
    env_line: Annotated[Optional[list[str]], typer.Option(
        "--env-line", help="env var NAME added (never the value)")] = None,
    script: Annotated[Optional[list[str]], typer.Option(
        "--script", help="script/hook file installed")] = None,
) -> None:
    artifact, link, uses_link = list(artifact or []), list(link or []), list(uses_link or [])
    job, config_key = list(job or []), list(config_key or [])
    env_line, script = list(env_line or []), list(script or [])
    root = find_home(ctx.obj)
    lock = load_lock(root)
    entry = {
        "version": version,
        "source_root": source_root,
        "artifacts": {str(artifact_path(a)): sha256(artifact_path(a)) for a in artifact},
        "links": _link_records("--link", link),
        # Kept apart from `links`: every `links` basename is a NAME CLAIM (names.py
        # lock_link_names), so a consumer holding a provider's skill there would make the
        # provider's own upgrade collide with itself (exit 17).
        "uses_links": _link_records("--uses-link", uses_link),
        "cron_owned": list(job),
        "config_keys": list(config_key),
        "env_lines": list(env_line),
        "scripts": list(script),
    }
    _refuse_staging(root, list(entry["artifacts"]) + [link_target_of(v) for v in entry["links"].values()]
                    + [link_target_of(v) for v in entry["uses_links"].values()])
    both = sorted(set(entry["links"]) & set(entry["uses_links"]))
    if both:
        fail(Exit.GENERIC, f"{both[0]} given as both --link and --uses-link — a link is "
                           f"this capability's own skill or a used one, never both")
    # One owner per link. Two entries recording the same path is how a provider's upgrade
    # once moved a consumer's link out from under it: whichever re-recorded last won.
    mine = set(entry["links"]) | set(entry["uses_links"])
    for other, held in sorted(lock["installs"].items()):
        if other == capability:
            continue
        for path in sorted(mine & (set(held.get("links") or {}) | set(held.get("uses_links") or {}))):
            fail(Exit.LINK_OWNED, f"LINK_OWNED: {path} is already recorded by '{other}' — one "
                                  f"owner per link; re-record '{other}' without it first "
                                  f"(start from `aos-cap show {other}`)")
    source = source_dir(root, capability, source_root)
    if source is not None:
        entry["adapted"] = adapted_digests(Package(source, root))
    lock["installs"][capability] = entry
    save_lock(root, lock)
    print(f"recorded {capability}@{version}: "
          f"{len(entry['artifacts'])} artifacts, {len(entry['links'])} links, "
          f"{len(entry['cron_owned'])} cron jobs"
          + (f", {len(entry['uses_links'])} uses links" if entry["uses_links"] else ""))


def _link_records(flag: str, values: list[str]) -> dict:
    out = {}
    for value in values:
        agent, path = parse_agent_link(flag, value)
        out[_abs(path)] = link_record(agent, readlink_or_fail(path))
    return out


def _abs(path: str) -> str:
    return os.path.normpath(str(Path(path).expanduser().absolute()))


def _refuse_staging(root: Path, paths: list[str]) -> None:
    """A staged render is not installed yet: `aos-cap swap` moves it to `rendered/<id>`, so
    a recorded `.staging` path would be MISSING the moment the gate is approved."""
    stagings = {os.path.normpath(str(staging_root(root).absolute())),
                os.path.normpath(str(staging_root(root).resolve()))}
    for path in paths:
        if any(path == s or path.startswith(s + os.sep) for s in stagings):
            fail(Exit.WRONG_PLACE, f"{path} is inside the staging area — record the live render "
                                   f"(after `aos-cap swap`), never a staged one")


@app.command("rehash", help="re-hash a capability's recorded artifacts in place "
                            "(after an approved evolve)")
def cmd_rehash(ctx: typer.Context, capability: str) -> None:
    root = find_home(ctx.obj)
    lock, entry = get_entry(root, capability)
    _refuse_staging(root, list(entry.get("artifacts", {})))
    kept, dropped = {}, []
    for path in entry.get("artifacts", {}):
        if Path(path).is_file():
            kept[path] = sha256(path)
        else:
            dropped.append(path)
    if dropped and not kept:
        fail(Exit.ARTIFACT_MISSING,
             f"{capability}: every recorded artifact is gone — that is a broken "
             f"install, not a rehash. Re-install, or `aos-cap remove` the entry.")
    entry["artifacts"] = kept
    source = source_dir(root, capability)
    package = Package(source, root) if source is not None else None
    # Source that moved on since the install did not produce the live text: a digest of it
    # would make the next upgrade keep the old text as current.
    entry["adapted"] = adapted_digests(package) if (
        package and package.data["version"] == entry["version"]) else {}
    save_lock(root, lock)
    for path in dropped:
        print(f"dropped (no longer on disk): {path}")
    print(f"rehashed {capability}: {len(kept)} artifacts"
          + (f", {len(dropped)} dropped" if dropped else ""))


@app.command("verify", help="re-hash artifacts vs disk; 13 on drift")
def cmd_verify(ctx: typer.Context, capability: Optional[str] = typer.Argument(None)) -> None:
    root = find_home(ctx.obj)
    lock = load_lock(root)
    caps = [capability] if capability else sorted(lock["installs"])
    drift = []
    for cap in caps:
        if cap not in lock["installs"]:
            fail(Exit.NO_ENTRY, f"no lockfile entry for '{cap}'")
        for path, sha in lock["installs"][cap].get("artifacts", {}).items():
            p = Path(path)
            if not p.is_file():
                drift.append(f"{cap}: MISSING {path}")
            elif sha256(p) != sha:
                drift.append(f"{cap}: DRIFT {path}")
        entry = lock["installs"][cap]
        # A used skill's link is damaged in exactly the same ways as an own one, so the same
        # four labels apply — the upgrade prose branches on them without caring which kind.
        links = {**(entry.get("links") or {}), **(entry.get("uses_links") or {})}
        for path, record in links.items():
            target = link_target_of(record)
            p = Path(path)
            if not p.is_symlink():
                # present-but-not-a-link is the banned copy case; absent is a plain miss
                kind = "NOT A LINK (copies are banned)" if p.exists() else "MISSING LINK"
                drift.append(f"{cap}: {kind} {path}")
            elif link_target(p) != target:
                drift.append(f"{cap}: RELINKED {path} -> {link_target(p)} (recorded: {target})")
            elif not p.exists():
                drift.append(f"{cap}: DANGLING LINK {path} -> {target}")
    if drift:
        for line in drift:
            print(line)
        sys.exit(Exit.DRIFT)
    print(f"clean: {len(caps)} entr{'y' if len(caps) == 1 else 'ies'} verified")


@app.command("show", help="print a capability's entry as JSON")
def cmd_show(
    ctx: typer.Context,
    capability: str,
    agent: Annotated[Optional[str], typer.Option(
        "--agent", help="only the links and uses_links made for this agent")] = None,
) -> None:
    root = find_home(ctx.obj)
    _, entry = get_entry(root, capability)
    if agent is not None:
        entry = {**entry, **{key: {path: rec for path, rec in (entry.get(key) or {}).items()
                                   if link_agent_of(rec) == agent}
                             for key in ("links", "uses_links")}}
    json.dump(entry, sys.stdout, indent=2, default=str)
    print()


# `list` shadows the builtin, so the function is named for what it does and the verb name
# is declared on the decorator — the CLI surface is unchanged.
@app.command("list", help="installed capabilities + versions")
def list_installs(ctx: typer.Context) -> None:
    root = find_home(ctx.obj)
    lock = load_lock(root)
    for cap, entry in sorted(lock["installs"].items()):
        print(f"{cap}  {entry.get('version', '?')}  "
              f"{len(entry.get('artifacts', {}))} artifacts  "
              f"{len(entry.get('links', {}))} links  "
              f"{len(entry.get('cron_owned', []))} cron jobs"
              + (f"  {len(entry['uses_links'])} uses links" if entry.get("uses_links") else ""))


@app.command("remove", help="drop a capability's entry (after the removal walk)")
def cmd_remove(ctx: typer.Context, capability: str) -> None:
    root = find_home(ctx.obj)
    lock, _ = get_entry(root, capability)
    live = live_dir(root, capability)
    lives = {os.path.normpath(str(live.absolute())), os.path.normpath(str(live.resolve()))}
    still = []
    for other, held in sorted(lock["installs"].items()):
        if other == capability:
            continue
        for link, record in sorted({**(held.get("links") or {}),
                                    **(held.get("uses_links") or {})}.items()):
            target = link_target_of(record)
            t = os.path.normpath(target)
            if any(t == l or t.startswith(l + os.sep) for l in lives):
                still.append((link, other, target))
    if still:
        for link, other, target in still:
            print(f"STILL_LINKED: {link} (recorded by '{other}') -> {target}", file=sys.stderr)
        others = ", ".join(f"'{o}'" for o in sorted({o for _, o, _ in still}))
        fail(Exit.STILL_LINKED, f"{capability} is still linked into by {others} — remove or "
                                f"re-record those links on {others} first")
    del lock["installs"][capability]
    save_lock(root, lock)
    print(f"removed lockfile entry for {capability}")
