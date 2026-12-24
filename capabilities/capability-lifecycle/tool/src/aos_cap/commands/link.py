"""`link` — the skill symlinks of a live render: the placement table (`aos-cap skills`) laid
over the cheat-sheet's `mapping.skill.where`. Everything is checked before the first link is
written. Stdout is the `aos-cap record` flags for what now exists."""

import os
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer

from ..constants import LOCK_REL
from ..errors import Exit, fail
from ..household import find_home
from ..lockfile import (
    link_agent_of, link_target, link_target_of, load_lock, parse_agent_link,
)
from ..manifest import skill_rows
from ..mechanical import source_dir
from ..rendered import check_id, live_dir
from ..sheets import load_sheet, skill_place
from ..vendor import SKILLS, staging_dir, vendor_dir, vendored_dir

app = typer.Typer()


def _placements(data: dict, rows: list[dict], live: Path, home: Path, entry: dict,
                agent: Optional[str], adopted: dict[str, str], dry_run: bool) -> list[tuple[str, str, Path]]:
    """[(flag, agent, render)] — root skills go to `agent` when given, else to the agents the
    lockfile says hold them, else to `main`."""
    held: dict[str, list[str]] = {}
    for record in (entry.get("links") or {}).values():
        held.setdefault(Path(link_target_of(record)).name, []).append(link_agent_of(record))
    names = {a["id"]: a["installed_name"] for a in data["agents"]}   # placement speaks in ids
    unknown = sorted(set(adopted) - set(names.values()) - {"main"})
    if unknown:
        fail(Exit.GENERIC, f"--adopted {unknown[0]}=…: this capability ships no such agent "
                           f"(it ships {', '.join(sorted(names.values())) or 'none'})")
    names = {i: adopted.get(n, n) for i, n in names.items()}
    own = set(names.values())
    receivers = sorted({a for r in rows if "main" in r["agents"]
                        for a in held.get(r["installed_name"], [])} - own)
    receivers = [agent] if agent else receivers or [adopted.get("main", "main")]

    def holders(name: str) -> list[str]:
        """The agents a root skill goes to: those that hold it, else every receiver."""
        return ([] if agent else sorted(set(held.get(name, [])) - own)) or receivers

    out = []
    for r in rows:
        render = live / "skills" / r["installed_name"]
        for a in r["agents"]:
            if a == "main":
                out += [("--link", t, render) for t in holders(r["installed_name"])]
            elif agent is None:
                out.append(("--link", names.get(a, a), render))
    if agent is None:
        for u in data["uses"]:
            render = live_dir(home, u["capability"]) / "skills" / u["installed_name"]
            out += [("--uses-link", names.get(a, a), render) for a in u["agents"]]
    for v in data["vendored"]:
        folder = vendored_dir(home, v["skill"])
        # An aid, never a gate: offline, the capability still installs without it.
        if not folder.is_dir() and not (dry_run and (staging_dir(home) / SKILLS / v["skill"]).is_dir()):
            print(f"not downloaded: {v['source']}/{v['skill']} — run `aos-cap vendor stage`",
                  file=sys.stderr)
            continue
        to = {t for name in v["by"] for t in holders(name)}
        if agent is None:
            to |= {names.get(a, a) for a in v["agents"] if a != "main"}
        out += [("--uses-link", t, folder) for t in sorted(to)]
    return out


@app.command("link", help="create the skill symlinks of a live render where the cheat-sheet "
                          "puts them, and print the `record` flags for them")
def cmd_link(
    ctx: typer.Context,
    capability: Annotated[str, typer.Argument(help="capability id, live after `swap`")],
    agent: Annotated[Optional[str], typer.Option(
        "--agent", help="give the capability's root skills to this agent, and link nothing "
                        "else")] = None,
    adopted: Annotated[Optional[list[str]], typer.Option(
        "--adopted", help="repeatable <installed-agent-name>=<agent>: this capability's agent "
                          "runs as an agent of another name; main=<agent> when the agent that "
                          "gets the root skills is not the harness's default one")] = None,
    harness: Annotated[Optional[str], typer.Option(
        "--harness", help="harness runtime (default: the recorded harness)")] = None,
    dry_run: Annotated[bool, typer.Option(
        "--dry-run", help="check and print, create nothing")] = False,
) -> None:
    home = find_home(ctx.obj)
    check_id(capability)
    source = source_dir(home, capability)
    if source is None:
        fail(Exit.NO_ENTRY, f"no source for '{capability}' in personal/ or upstream/")
    data, rows = skill_rows(source)
    _, mapping = load_sheet(home, source, harness, "link needs the harness's skills folder")
    installs = load_lock(home)["installs"] if (home / LOCK_REL).is_file() else {}
    entry, live = installs.get(capability) or {}, live_dir(home, capability)
    mine = {**(entry.get("links") or {}), **(entry.get("uses_links") or {})}
    others = {path: cap for cap, e in installs.items() if cap != capability
              for path in [*(e.get("links") or {}), *(e.get("uses_links") or {})]}

    plan, taken = [], []
    for flag, to, render in _placements(data, rows, live, home, entry, agent,
                                         dict(parse_agent_link("--adopted", a) for a in adopted or []), dry_run):
        # A dry run is the gate's plan: nothing is swapped live yet, no new agent is created.
        if not render.is_dir() and not dry_run:
            fail(Exit.ARTIFACT_MISSING, f"{render} is not live — install or `swap` it first")
        path = skill_place(mapping, to, render.name)
        if path is None:
            print(f"by hand: {to} gets {render} ({flag} {to}=<path>)", file=sys.stderr)
            continue
        if to != "main" and not path.parent.parent.is_dir():
            problem = (f"{path.parent.parent} does not exist — create agent '{to}' first, "
                       f"or name the agent it runs as: --adopted {to}=<agent>")
            if not dry_run:
                fail(Exit.NO_ENTRY, problem)
            print(problem, file=sys.stderr)
        target = link_target(path) if path.is_symlink() else None
        if target != str(render) and os.path.lexists(path) and not (
                target and (str(path) in mine or live in Path(target).parents)):
            taken.append(f"{path} holds something this capability did not put there")
        elif str(path) in others:
            if target == str(render) and vendor_dir(home) in render.parents:
                print(f"already linked by '{others[str(path)]}': {path}", file=sys.stderr)
                continue
            taken.append(f"{path} is recorded by '{others[str(path)]}'")
        plan.append((flag, to, path, render, target))
    if taken:
        fail(Exit.LINK_OWNED, "one owner per link:\n  " + "\n  ".join(taken))
    for flag, to, path, render, target in plan:
        if not dry_run and target != str(render):
            path.parent.mkdir(parents=True, exist_ok=True)
            if target is not None:
                path.unlink()
            path.symlink_to(render)
        print(f"{flag} {to}={path}")
