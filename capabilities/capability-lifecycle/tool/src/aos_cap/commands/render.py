"""`render` — the one verb that materializes a skill or an agent: the skill's folder at
`<out>/<installed-name>/`, stamped, or (`--agent`) the agent's folder minus its `skills/` at
`<out>/<agent>/`, with every value and name slot resolved (`mechanical.py`). Idempotent; the
only judgment anywhere near it is the caller's choice of `--out`, which is exactly why most
of this module is the guard that rejects a destination inside the package."""

import shutil
from pathlib import Path
from typing import Annotated, Optional

import typer

from ..errors import Exit, fail
from ..household import find_home_soft
from ..mechanical import Package
from ..rendered import ensure_rendered_root, is_under, staging_root

app = typer.Typer()


@app.command("render", help="copy one skill to its installed name, or one agent's folder "
                            "with --agent, resolving every {{mod:}} value, <aos_home> and name slot; says "
                            "`adapt` when the user's prose still has to be woven in")
def cmd_render(
    ctx: typer.Context,
    dir: Annotated[str, typer.Argument(help="capability directory")],
    out: Annotated[str, typer.Option(
        "--out", help="parent dir for the render (…/skills)")],
    skill: Annotated[Optional[str], typer.Argument(
        help="capability-local skill id (root or agent-private)")] = None,
    agent: Annotated[Optional[str], typer.Option(
        "--agent", help="render this agent's folder (minus its skills/) instead of a skill")] = None,
    force: Annotated[bool, typer.Option(
        "--force", help="re-render over an existing render")] = False,
    harness: Annotated[Optional[str], typer.Option(
        "--harness", help="harness runtime whose cheat-sheet names MCP tools for {{tool:}} "
                          "slots (default: the recorded harness)")] = None,
) -> None:
    if (skill is None) == (agent is None):
        fail(Exit.GENERIC, "give exactly one of <skill-id> or --agent <agent>")
    cap_dir = Path(dir).resolve()
    home = find_home_soft(ctx.obj)
    package = Package(cap_dir, home)
    data = package.data
    if agent is None:
        row = next((r for r in data["skills"] if r["id"] == skill), None)
        if row is None:
            fail(Exit.NO_ENTRY, f"{cap_dir.name}: no skill '{skill}'")
        unit, label = f"skills/{row['installed_name']}", skill
        dest = Path(out).expanduser() / row["installed_name"]
    else:
        unit, label = f"agents/{agent}", f"agent {agent}"
        if unit not in package.units:
            fail(Exit.NO_ENTRY, f"{cap_dir.name}: no agent '{agent}'")
        dest = Path(out).expanduser() / agent
    src = package.units[unit][0]
    # `--out` must never point inside the package being rendered. Two distinct failures:
    #
    #   1. DATA LOSS, when dest lands on the source itself (the entry skill, whose id
    #      equals the capability's, so `installed_name == skill`). The rmtree below
    #      runs before the copytree, so the user's hand-written skill and its whole
    #      reference/ tree are deleted and then the copy dies on what it just removed.
    #   2. LITTER, when dest lands elsewhere under the package (`skills/drain` renders to
    #      `skills/<prefix>drain`): a second skill the package never wrote, which every
    #      later `manifest`, `skills` and `render` then discovers as its own.
    #
    # Rejecting the whole package directory covers both, and is what the skills mean by
    # "render into staging": somewhere outside the package (`rendered/.staging/<id>/`).
    src_r, dest_r, pkg_r = src.resolve(), dest.resolve(), cap_dir.resolve()
    if dest_r == pkg_r or pkg_r in dest_r.parents:
        fail(Exit.GENERIC,
             f"--out points inside the package being rendered ({dest}) — that would "
             f"{'delete the source' if dest_r == src_r else 'add a skill or agent the package never wrote'}. "
             f"Render to a destination outside {cap_dir}.")
    # Inside the household, a render is written to exactly one place: the staging area,
    # where the gate can diff it before `aos-cap swap` puts it live. An allow rule, not a
    # block list: `--force` below is rmtree-then-copy, so `--out rendered/<id>/skills`
    # would replace a live render (hook scripts, gate plugins) with no gate and no trash,
    # and `personal/` holds source only. Decided on resolved paths, so a
    # `.staging/../<id>` or a symlinked `.staging/<id>` lands where it really points.
    # Outside the household (a golden snapshot re-render, a scratch dir) stays allowed.
    # …and to the capability's OWN stage, `.staging/<id>/`: `--out .staging` alone would land
    # at `.staging/<installed-name>/`, a mis-shaped stage `swap` accepts on a first install.
    own_stage = staging_root(home).resolve() / cap_dir.name if home is not None else None
    if home is not None and is_under(dest.parent, home) and not (
            own_stage in dest_r.parents):
        fail(Exit.WRONG_PLACE,
             f"--out {out} is inside the household but not under {staging_root(home)}/{cap_dir.name}/… "
             f"— a render is written to staging and put live by `aos-cap swap`.")
    if dest.is_symlink():
        # A link where the render belongs is someone else's artifact, not ours to rmtree.
        fail(Exit.GENERIC,
             f"{dest} is a symlink — remove it first (renders are real directories)")
    if dest.exists() and not dest.is_dir():
        fail(Exit.GENERIC, f"{dest} exists and is not a directory")
    if dest.is_dir() and any(dest.iterdir()) and not force:
        fail(Exit.GENERIC, f"{dest} exists and is not empty (pass --force to re-render in place)")
    if dest.exists():
        shutil.rmtree(dest)
    if home is not None and is_under(dest.parent, home):
        ensure_rendered_root(home)
    unfilled = package.write(unit, dest, harness)
    print(f"rendered {cap_dir.name}:{label} -> {dest}")
    if unfilled:
        print(f"unfilled: {', '.join(unfilled)} (no answer in MOD.md)")
    if unit in package.adapted:
        print("adapted: unchanged input, the live text is kept" if package.reuse(unit, dest)
              else "adapt: weave the MOD.md statements into the *.md bodies here")
