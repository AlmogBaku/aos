"""aos-cap — the deterministic half of a capability's lifecycle (ARCHITECTURE §2.4).

No judgment anywhere: files, stdout and exit codes are the whole interface. Four
areas of work, which is why the tool is named for the capability and not for the
lockfile — only the last group is lockfile bookkeeping:

  manifest  parse + validate a CAPABILITY.md -> JSON on stdout
  skills    compute each skill's INSTALLED name; --check IS the collision gate
  agents    the same, for the agents it ships — one flat namespace, one exit code
  mcps      the MCP servers it declares, and the agents each goes to
  render    copy one skill to its installed name, resolving its name slots
            (mechanical, idempotent)
  adapt     ask the harness, in one call without tools, for the edits that weave the user's
            MOD.md statements into a staged unit marked adapt, and apply them
  swap/discard  put a staged render (rendered/.staging/<id>) live, or decline it —
            the old or declined render goes to the OS trash
  link      create the skill symlinks of a live render, and print the `record` flags for them
  vendor    stage, swap, discard, list and remove the third-party skills capabilities
            declare as owner/repo/skill (<aos_home>/vendor, a skills.sh project)
  home      print the resolved household root
  harness   record or show the harness this household installs into
  init/record/rehash/verify/show/list/remove  own the lockfile
  (<aos_home>/.aos/installs.lock.yaml — the aos household root, e.g. ~/aos)

The lockfile is THIS TOOL'S file: agents call verbs, never edit the YAML.
Exit codes: 0 ok · 1 generic (e.g. init over an existing lockfile) · 12 manifest
invalid · 13 drift · 14 no such entry · 15 no home · 16 artifact missing ·
17 skill-or-agent-name collision · 18 unresolvable {{skill:}}/{{agent:}}/{{tool:}} slot ·
19 a link another lockfile entry already records (one owner per link) · 20 no harness
recorded (`harness set` first) · 21 not a capability id, or a symlinked render directory ·
22 nothing staged · 23 the staged render bakes its own staging path or drops a linked
target · 24 a path the household layout forbids there (render --out outside staging,
record/rehash of a staged path) · 26 an interrupted swap's old render was put back live ·
27 remove while another entry still links into this capability's render ·
28 swap of a file edited where nothing may be adapted · 29 adapt got no usable edits from the
harness (the staged render is unchanged) · 30 the skills CLI failed (nothing is staged).
"""

from typing import Optional

import typer

from .commands._shared import GlobalOpts, version_callback
from .commands.inspect import app as inspect_app
from .commands.render import app as render_app
from .commands.adapt import app as adapt_app
from .commands.link import app as link_app
from .commands.vendor import app as vendor_app
from .commands.harness import app as harness_app
from .commands.lockfile import app as lockfile_app
from .commands.rendered import app as rendered_app

app = typer.Typer(rich_markup_mode=None, add_completion=False,
                  help="Deterministic lifecycle bookkeeping for aos capabilities: the "
                       "manifest, the installed skill and agent names, the render, and "
                       "the lockfile. See `--help` per verb. "
                       "NOTE: --home is global, so it goes BEFORE the verb "
                       "(`aos-cap --home ~/aos record …`, never `aos-cap record --home …`) "
                       "— the same shape the `kb` tool's --base has.")

app.add_typer(inspect_app)
app.add_typer(render_app)
app.add_typer(adapt_app)
app.add_typer(link_app)
app.add_typer(vendor_app)
app.add_typer(lockfile_app)
app.add_typer(harness_app)
app.add_typer(rendered_app)


@app.callback()
def main_callback(
    ctx: typer.Context,
    home: Optional[str] = typer.Option(
        None, "--home", help="household root (else $AOS_HOME, else ~/aos; never "
                             "searched for). `init` alone requires it named"),
    version: bool = typer.Option(
        False, "--version", callback=version_callback, is_eager=True),
):
    # Deliberately LAZY: never calls find_home() here — only stashes the raw string the
    # user passed. See commands/_shared.py's docstring for why (init must accept a
    # household that does not exist yet; every other verb must reject one).
    ctx.obj = GlobalOpts(home=home)


def main():
    app()


if __name__ == "__main__":
    main()
