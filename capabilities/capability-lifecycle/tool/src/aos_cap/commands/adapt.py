"""`adapt` — between `render` and the gate: every staged unit marked adapt that still is the
plain render gets the user's MOD.md statements, from one harness call per unit."""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Optional

import typer

from ..adapt import Unusable, adapt_unit, one_shot
from ..errors import Exit, fail
from ..household import find_home
from ..mechanical import Package, same_tree, source_dir
from ..rendered import check_id, staged_dir

app = typer.Typer()


@app.command("adapt", help="weave the MOD.md statements into the staged units marked adapt, "
                           "with one harness call each; 29 when a unit got no usable edits")
def cmd_adapt(
    ctx: typer.Context,
    capability: Annotated[str, typer.Argument(help="capability id, staged by `render`")],
    harness: Annotated[Optional[str], typer.Option(
        "--harness", help="harness runtime to ask (default: the recorded harness)")] = None,
) -> None:
    home = find_home(ctx.obj)
    check_id(capability)
    staged = staged_dir(home, capability)
    if not staged.is_dir():
        fail(Exit.NOT_STAGED, f"nothing staged for '{capability}' at {staged}")
    source = source_dir(home, capability)
    if source is None:
        fail(Exit.NO_ENTRY, f"no source for '{capability}' in personal/ or upstream/")
    package = Package(source, home)
    todo = []
    with tempfile.TemporaryDirectory(prefix="aos-cap-") as tmp:
        for unit in sorted(u for u in package.adapted if (staged / u).is_dir()):
            plain = Path(tmp) / unit
            plain.parent.mkdir(exist_ok=True)
            package.write(unit, plain, harness)
            if not same_tree(plain, staged / unit) or package.reuse(unit, plain):
                print(f"{capability}:{unit}: already adapted")
            elif not package.mod.body:
                print(f"{capability}:{unit}: MOD.md has no statements")
            else:
                todo.append(unit)
    if not todo:
        return
    command, env = one_shot(home, source, harness)

    def ask(unit: str):
        try:
            return adapt_unit(package, unit, staged / unit, command, env)
        except Unusable as e:
            return e

    failed = False
    with ThreadPoolExecutor(4) as pool:
        for unit, result in zip(todo, pool.map(ask, todo)):
            if isinstance(result, Unusable):
                failed = True
                print(f"aos-cap: adapt: {unit}: {result}", file=sys.stderr)
            else:
                print(f"adapted {capability}:{unit}: {result} edit{'' if result == 1 else 's'}")
    if failed:
        fail(Exit.ADAPT_FAILED, "the units above are unchanged — run `aos-cap adapt` again, or "
                                "weave the statements into their *.md bodies by hand")
