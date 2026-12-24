"""`render` — the one verb that materializes a skill or an agent: copy the skill's folder
to `<out>/<installed-name>/` and stamp its frontmatter, or (`--agent`) copy the agent's
folder minus its `skills/` to `<out>/<agent>/` unstamped; either way resolve the
`{{skill:}}`/`{{agent:}}`/`{{tool:}}` slots the prose carries. Mechanical and idempotent;
the only judgment anywhere near it is the caller's choice of `--out`, which is exactly
why most of this module is the guard that rejects a destination inside the package."""

import re
import shutil
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
import yaml

from ..errors import Exit, fail
from ..household import find_home_soft
from ..manifest import skill_rows
from ..rendered import ensure_rendered_root, is_under, staging_root
from ..sheets import load_tool_names
from ..slots import has_tool_slot, resolve_tree

app = typer.Typer()


def stamp_render(path: Path, name: str, origin: str) -> None:
    """Rewrite the render's frontmatter `name` to the installed name and stamp origin.

    Parses and re-emits the frontmatter rather than editing lines. The stamp lives at
    `metadata.aos.origin` — inside the Agent Skills spec's own extension hatch, because
    SKILL.md is somebody else's schema and we are the vendor in it. That makes the write a
    MERGE: `metadata.<harness>.*` is legitimate sibling data a line-based writer could not
    see, so appending a key would leave a stale nested one intact and clobber nothing it
    meant to. Losing comment and key-order fidelity is acceptable here and nowhere else:
    this runs on a render, which is a generated artifact.
    """
    text = path.read_text()
    if not text.startswith("---\n"):
        fail(Exit.MANIFEST_INVALID, f"{path}: no YAML frontmatter block")
    m = re.search(r"^---\s*$", text[4:], flags=re.M)
    if m is None:
        fail(Exit.MANIFEST_INVALID, f"{path}: unterminated frontmatter block")
    end = 4 + m.start()
    try:
        data = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as e:
        fail(Exit.MANIFEST_INVALID, f"{path}: frontmatter is not valid YAML: {e}")
    if not isinstance(data, dict):
        fail(Exit.MANIFEST_INVALID, f"{path}: frontmatter must be a YAML mapping")
    if "name" not in data:
        fail(Exit.MANIFEST_INVALID, f"{path}: frontmatter has no name: field")

    data["name"] = name
    meta = data.get("metadata")
    if not isinstance(meta, dict):
        meta = {}
    aos = meta.get("aos")
    if not isinstance(aos, dict):
        aos = {}
    aos["origin"] = origin                # ours to overwrite; siblings are not
    meta["aos"] = aos
    data["metadata"] = meta

    body = text[end + len(m.group(0)):].lstrip("\n")
    fm = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
    path.write_text(f"---\n{fm}---\n{body}")


@app.command("render", help="copy one skill to its installed name, or one agent's folder "
                            "with --agent, resolving {{skill:}}/{{agent:}} name slots "
                            "(idempotent)")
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
    data, rows = skill_rows(cap_dir)
    if agent is None:
        row = next((r for r in rows if r["id"] == skill), None)
        if row is None:
            fail(Exit.NO_ENTRY, f"{cap_dir.name}: no skill '{skill}'")
        src, label = cap_dir / row["path"], skill
        dest = Path(out).expanduser() / row["installed_name"]
    else:
        if agent not in {a["id"] for a in data["agents"]}:
            fail(Exit.NO_ENTRY, f"{cap_dir.name}: no agent '{agent}'")
        src, label = cap_dir / "agents" / agent, f"agent {agent}"
        dest = Path(out).expanduser() / agent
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
    home = find_home_soft(ctx.obj)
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
    # Bytecode is regenerated where the render runs, never shipped — and the gate hides it.
    # An agent's render leaves its private `skills/` behind: those render as skills.
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(src, dest, ignore=ignore if agent is None else (
        lambda d, names: set(ignore(d, names)) | ({"skills"} if Path(d) == src else set())))
    if agent is None:
        stamp_render(dest / "SKILL.md", row["installed_name"],
                     f"{cap_dir.name}@{data.get('version')}")
    # Computed names, applied to prose (§2.5). A `{{mod:}}` slot survives — the agentic
    # transform owns it — but a `{{skill:}}`/`{{agent:}}` slot naming nothing is a dangling
    # reference the render must not ship: silent pass-through is exactly what let a
    # `skill_prefix` rename invalidate a hundred references with green CI.
    tool_names = None
    if has_tool_slot(dest):
        try:
            tool_names = load_tool_names(home, cap_dir, harness)
        except SystemExit:
            shutil.rmtree(dest, ignore_errors=True)
            raise
    errors = resolve_tree(dest, cap_dir, data, tool_names)
    if errors:
        # The render already landed. Leaving it would be a half-substituted skill that
        # reads as complete to the next step — remove it, so the failure is total.
        shutil.rmtree(dest, ignore_errors=True)
        for e in errors:
            print(f"aos-cap: render: {e}", file=sys.stderr)
        fail(Exit.SLOT_UNRESOLVABLE,
             f"{cap_dir.name}:{label}: {len(errors)} unresolvable name slot(s) — the render "
             f"was removed. Fix the slot in the package (a skill/agent id it names must be "
             f"shipped; a cross-capability slot needs `<cap>/<id>`).")
    print(f"rendered {cap_dir.name}:{label} -> {dest}")
