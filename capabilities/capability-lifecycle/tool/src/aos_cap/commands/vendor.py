"""`vendor` — download, review and update the third-party skills capabilities declare as
`owner/repo/skill`. Same shape as a render: staged, shown, then `vendor swap` or `vendor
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
from ..rendered import refuse_links, trash
from ..vendor import (
    LOCK, SKILLS, abandon, locked, refuse_escapes, run_cli, stage, staging_dir, vendor_dir,
    vendored_dir,
)

app = typer.Typer()
vendor_app = typer.Typer(help="third-party skills under <aos_home>/vendor: stage a download or "
                              "an update, then swap or discard it")
app.add_typer(vendor_app, name="vendor")


def _users(home: Path) -> dict[str, list[str]]:
    """{vendored skill: the capabilities whose recorded links target it}."""
    out: dict[str, set[str]] = {}
    installs = load_lock(home)["installs"] if (home / LOCK_REL).is_file() else {}
    for cap, entry in installs.items():
        for record in {**(entry.get("links") or {}), **(entry.get("uses_links") or {})}.values():
            target = Path(link_target_of(record))
            if target.parent == vendor_dir(home) / SKILLS:
                out.setdefault(target.name, set()).add(cap)
    return {name: sorted(caps) for name, caps in out.items()}


@vendor_app.command("stage", help="download what a capability declares and vendor/ lacks, or "
                                  "(--update) the newest version of every skill there")
def cmd_stage(
    ctx: typer.Context,
    dir: Annotated[Optional[str], typer.Argument(help="capability directory")] = None,
    update: Annotated[bool, typer.Option("--update")] = False,
) -> None:
    if (dir is None) == (not update):
        fail(Exit.GENERIC, "give exactly one of <capability directory> or --update")
    home = find_home(ctx.obj)
    refuse_links(vendor_dir(home), staging_dir(home))
    before = locked(vendor_dir(home))
    wanted = []
    for v in validated_manifest(Path(dir))["vendored"] if dir else []:
        have = before.get(v["skill"])
        if have is None:
            wanted.append(v)
        elif str(have.get("source")).lower() != v["source"].lower():
            fail(Exit.NAME_COLLISION, f"vendor/ already holds a skill '{v['skill']}' from "
                                      f"{have.get('source')}; {v['source']} ships another one")
    if not wanted and not (update and before):
        print("nothing to stage")
        return
    staged = stage(home)
    for v in wanted:
        source = v["source"] + (f"#{v['ref']}" if v["ref"] else "")
        run_cli(staged, "add", source, "-s", v["skill"], "-a", "universal", "-y")
    if update:
        run_cli(staged, "update", *before, "-p", "-y")
    after = locked(staged)
    gone = [n for n in [*before, *(v["skill"] for v in wanted)] if n not in after]
    if gone:
        abandon(staged)
        fail(Exit.VENDOR_FAILED, f"the skills CLI reported success and left no {', '.join(gone)}")
    refuse_escapes(staged)
    changed = False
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


@vendor_app.command("swap", help="put the staged skills live; the old ones go to the OS trash")
def cmd_swap(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    live, staged = vendor_dir(home), staging_dir(home)
    refuse_links(live, staged)
    if not (staged / LOCK).is_file():
        fail(Exit.NOT_STAGED, f"nothing staged at {staged}")
    aside = staged / "replaced"
    aside.mkdir(exist_ok=True)
    for part in (SKILLS, Path(LOCK)):
        if (live / part).exists():
            os.rename(live / part, aside / part.name)
        os.rename(staged / part, live / part)
    trash(staged)
    print(f"swapped: {', '.join(locked(live))}")


@vendor_app.command("discard", help="decline what is staged; the live skills are untouched")
def cmd_discard(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    staged = staging_dir(home)
    refuse_links(vendor_dir(home), staged)
    if not staged.is_dir():
        fail(Exit.NOT_STAGED, f"nothing staged at {staged}")
    trash(staged)
    print("discarded the staged skills (in the trash)")


@vendor_app.command("list", help="each vendored skill: name, repo, commit, who links it")
def cmd_list(ctx: typer.Context) -> None:
    home = find_home(ctx.obj)
    users = _users(home)
    for name, s in locked(vendor_dir(home)).items():
        print(f"{name}\t{s.get('source')}\t{s.get('commit')}\t{','.join(users.get(name, [])) or '-'}")


@vendor_app.command("remove", help="drop a vendored skill nothing links (27 while one does)")
def cmd_remove(ctx: typer.Context, skill: str) -> None:
    home = find_home(ctx.obj)
    if skill not in locked(vendor_dir(home)):
        fail(Exit.NO_ENTRY, f"vendor/ holds no skill '{skill}'")
    users = _users(home).get(skill)
    if users:
        fail(Exit.STILL_LINKED, f"{vendored_dir(home, skill)} is still linked by {', '.join(users)}")
    run_cli(vendor_dir(home), "remove", skill, "-y")
    print(f"removed {skill}")
