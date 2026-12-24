"""`vendor` — download, review and update what comes from other people's repos: the skills
capabilities declare as `owner/repo/skill`, and capabilities themselves (`owner/repo/capability`). Same shape as a render: staged, shown, then `vendor swap` or `vendor
discard`."""

import os
from pathlib import Path
from typing import Annotated, Optional

import typer

from ..constants import LOCK_REL
from ..errors import Exit, fail
from ..household import find_home
from ..lockfile import link_target_of, load_lock
from ..manifest import validated_manifest
from ..mechanical import same_tree
from ..outside import (
    brings, locked_capabilities, missing, needs, parse_repo_capability, same_repo,
    stage_capabilities, write_capability_lock,
)
from ..rendered import refuse_links, trash
from ..vendor import (
    CAPS, PARTS, SKILLS, abandon, locked, refuse_escapes, run_cli, stage, staging_dir, vendor_dir,
    vendored_dir,
)

app = typer.Typer()
vendor_app = typer.Typer(help="third-party skills and capabilities under <aos_home>/vendor: stage a download or "
                              "an update, then swap or discard it")
app.add_typer(vendor_app, name="vendor")


def _installs(home: Path) -> dict:
    return load_lock(home)["installs"] if (home / LOCK_REL).is_file() else {}


def _users(home: Path) -> dict[str, list[str]]:
    """{vendored skill: the capabilities whose recorded links target it}."""
    out: dict[str, set[str]] = {}
    for cap, entry in _installs(home).items():
        for record in {**(entry.get("links") or {}), **(entry.get("uses_links") or {})}.values():
            target = Path(link_target_of(record))
            if target.parent == vendor_dir(home) / SKILLS:
                out.setdefault(target.name, set()).add(cap)
    return {name: sorted(caps) for name, caps in out.items()}


@vendor_app.command("stage", help="download a capability by its full name, what a capability "
                                  "declares and the household lacks, or (--update) the newest "
                                  "version of everything there")
def cmd_stage(
    ctx: typer.Context,
    dir: Annotated[Optional[str], typer.Argument(
        help="<owner>/<repo>/<capability>[@<tag>], or a capability directory")] = None,
    update: Annotated[bool, typer.Option("--update")] = False,
) -> None:
    if (dir is None) == (not update):
        fail(Exit.GENERIC, "give exactly one of <capability> or --update")
    home = find_home(ctx.obj)
    refuse_links(vendor_dir(home), staging_dir(home))
    before, had = locked(vendor_dir(home)), locked_capabilities(vendor_dir(home))
    named = None if dir is None or Path(dir).is_dir() else parse_repo_capability(dir)
    if named:
        names = [named]
    else:
        names = [f for f in map(parse_repo_capability, needs(Path(dir))) if f] if dir else []
    caps = [n for n in names if missing(home, n)]
    if update:
        caps = [{"id": n, **c} for n, c in had.items()]
    wanted = []
    # A capability that is not here yet cannot be validated against: it comes first, its
    # skills on the next call.
    for v in validated_manifest(Path(dir))["vendored"] if dir and not named and not caps else []:
        have = before.get(v["skill"])
        if have is None:
            wanted.append(v)
        elif str(have.get("source")).lower() != v["source"].lower():
            fail(Exit.NAME_COLLISION, f"vendor/ already holds a skill '{v['skill']}' from "
                                      f"{have.get('source')}; {v['source']} ships another one")
    if not wanted and not caps and not (update and before):
        print("nothing to stage")
        return
    staged = stage(home)
    if caps:
        stage_capabilities(home, staged, caps)
    for v in wanted:
        source = v["source"] + (f"#{v['ref']}" if v["ref"] else "")
        run_cli(staged, "add", source, "-s", v["skill"], "-a", "universal", "-y")
    if update and before:
        run_cli(staged, "update", *before, "-p", "-y")
    after = locked(staged)
    gone = [n for n in [*before, *(v["skill"] for v in wanted)] if n not in after]
    if gone:
        abandon(staged)
        fail(Exit.VENDOR_FAILED, f"the skills CLI reported success and left no {', '.join(gone)}")
    refuse_escapes(staged, *sorted((staged / SKILLS).iterdir()))
    changed = False
    for name, now in locked_capabilities(staged).items():
        new, old = staged / CAPS / name, vendor_dir(home) / CAPS / name
        if name not in had:
            print(f"new capability: {name} ({now['source']}) at {now['commit']}")
        elif not same_tree(old, new):
            print(f"update capability: {name} ({now['source']}) {had[name]['commit']} -> {now['commit']}")
        else:
            continue
        print("".join(f"  {line}\n" for line in brings(new)), end="")
        changed = True
    for name, now in after.items():
        was = before.get(name)
        if was is None:
            print(f"new: {name} ({now.get('source')}) at {now.get('commit')}")
        elif was.get("computedHash", was.get("commit")) != now.get("computedHash", now.get("commit")):
            print(f"update: {name} ({now.get('source')}) {was.get('commit')} -> {now.get('commit')}")
        else:
            continue
        changed = True
    if not changed:
        abandon(staged)
        print("nothing to stage")


@vendor_app.command("swap", help="put what is staged live; the old copy goes to the OS trash")
def cmd_swap(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    live, staged = vendor_dir(home), staging_dir(home)
    refuse_links(live, staged)
    if not staged.is_dir():
        fail(Exit.NOT_STAGED, f"nothing staged at {staged}")
    aside = staged / "replaced"
    aside.mkdir(exist_ok=True)
    for part in PARTS:
        if (staged / part).exists():
            if (live / part).exists():
                os.rename(live / part, aside / part.name)
            os.rename(staged / part, live / part)
    trash(staged)
    print(f"swapped: {', '.join([*locked_capabilities(live), *locked(live)])}")


@vendor_app.command("discard", help="decline what is staged; what is live is untouched")
def cmd_discard(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    staged = staging_dir(home)
    refuse_links(vendor_dir(home), staged)
    if not staged.is_dir():
        fail(Exit.NOT_STAGED, f"nothing staged at {staged}")
    trash(staged)
    print("discarded what was staged (in the trash)")


@vendor_app.command("list", help="each vendored capability (`installed` or -) and skill (who "
                                 "links it): name, repo, commit")
def cmd_list(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    users, installs = _users(home), _installs(home)
    for name, c in locked_capabilities(vendor_dir(home)).items():
        print(f"{c['source']}/{name}\t{c['source']}\t{c['commit']}\t{'installed' if name in installs else '-'}")
    for name, s in locked(vendor_dir(home)).items():
        print(f"{name}\t{s.get('source')}\t{s.get('commit')}\t{','.join(users.get(name, [])) or '-'}")


@vendor_app.command("remove", help="drop a skill nothing links, or a capability (by its full name) that "
                                   "is not installed; 27 otherwise")
def cmd_remove(ctx: typer.Context, name: str) -> None:
    home = find_home(ctx.obj)
    full = parse_repo_capability(name)
    if full:
        return _remove_capability(home, full)
    skill = name
    if skill not in locked(vendor_dir(home)):
        fail(Exit.NO_ENTRY, f"vendor/ holds no skill '{skill}'")
    users = _users(home).get(skill)
    if users:
        fail(Exit.STILL_LINKED, f"{vendored_dir(home, skill)} is still linked by {', '.join(users)}")
    run_cli(vendor_dir(home), "remove", skill, "-y")
    print(f"removed {skill}")


def _remove_capability(home: Path, full: dict) -> None:
    caps, cap_id = locked_capabilities(vendor_dir(home)), full["id"]
    if cap_id not in caps or not same_repo(caps[cap_id]["source"], full["source"]):
        fail(Exit.NO_ENTRY, f"vendor/ holds no capability {full['source']}/{cap_id}")
    if cap_id in _installs(home):
        fail(Exit.STILL_LINKED, f"{cap_id} is still installed")
    trash(vendor_dir(home) / CAPS / cap_id)
    del caps[cap_id]
    write_capability_lock(vendor_dir(home), caps)
    print(f"removed {full['source']}/{cap_id}")
