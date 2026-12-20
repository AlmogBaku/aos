"""What every command needs from the root `Typer()` callback: the one global option,
stashed on `ctx.obj` as `GlobalOpts` — and stashed RAW, unresolved. The callback never
calls `find_home()` itself; it only stores the string the user passed (or None).

That laziness is deliberate and load-bearing: `find_home()` (`--home`, else `$AOS_HOME`,
else `~/aos`) rejects a household with no `.aos/` directory, and `init` is the one verb
that must accept one — it is what creates the directory, and so it alone refuses the
`~/aos` default and wants the household named. An eager callback that resolved `--home`
itself would reject a fresh clone before `init`'s own body ever ran.

`GlobalOpts.home` is the attribute `find_home()`/`find_home_soft()` read."""

from dataclasses import dataclass

import typer

from ..constants import VERSION


@dataclass
class GlobalOpts:
    home: str | None = None


def version_callback(value: bool) -> None:
    if value:
        # Eager: prints to stdout and exits 0 before click checks for a subcommand.
        typer.echo(f"aos-cap {VERSION}")
        raise typer.Exit()
