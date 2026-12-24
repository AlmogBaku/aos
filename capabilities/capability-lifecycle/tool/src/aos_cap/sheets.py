"""What the tool reads from a harness's cheat-sheet: the MCP tool-name pattern (`mapping.mcp`,
for `render`'s `{{tool: <server>/<tool>}}` slots), the one-shot command (`mapping.one_shot`, for
`adapt`) and where a skill goes (`mapping.skill.where`, for `link`).

Which sheet: `--harness <runtime>` names the kit's `harness-<runtime>.md`; otherwise the
household's `.aos/harness.yml` names the installed `sheet` (what `aos-session` reads), falling
back to the kit's sheet for that runtime when the installed one is missing. The kit's sheet is
`<aos_home>/upstream/…/reference/harness-<runtime>.md`, else the kit the capability itself sits
in (a bare clone: `<kit>/capabilities/<id>` -> `<kit>/…`)."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .commands.harness import RUNTIME_RE, SHEET_REL, harness_record
from .errors import Exit, fail
from .frontmatter import frontmatter_soft


@dataclass
class ToolNames:
    template: str
    sanitize: Optional[str]

    def name(self, server: str, tool: str) -> str:
        if self.sanitize:
            server, tool = (re.sub(self.sanitize, "_", s) for s in (server, tool))
        return self.template.replace("{server}", server).replace("{tool}", tool)


def _kit_sheet(runtime: str, home: Optional[Path], cap_dir: Path) -> Optional[Path]:
    name = f"harness-{runtime}.md"
    roots = ([home / "upstream"] if home else []) + [Path(cap_dir).resolve().parent.parent]
    return next((p for p in (r / SHEET_REL / name for r in roots) if p.is_file()), None)


def load_sheet(home: Optional[Path], cap_dir: Path, runtime: Optional[str],
               need: str) -> tuple[Path, dict]:
    """(sheet path, its `mapping`). Exit 20 when no harness is known or it has no sheet."""
    sheet = None
    if runtime is None:
        record = harness_record(home) if home else None
        if record is None:
            fail(Exit.NO_HARNESS, f"{need}, and no harness is known — pass --harness <runtime> "
                                  f"or run `aos-cap harness set <runtime>`")
        runtime = str(record["harness"])
        recorded = Path(str(record.get("sheet") or "")).expanduser()
        sheet = recorded if recorded.is_file() else None
    elif not RUNTIME_RE.match(runtime):
        fail(Exit.GENERIC, f"'{runtime}' is not a harness runtime id (lowercase-hyphen)")
    sheet = sheet or _kit_sheet(runtime, home, cap_dir)
    if sheet is None:
        fail(Exit.NO_HARNESS, f"no cheat-sheet harness-{runtime}.md for harness '{runtime}'")
    return sheet, (frontmatter_soft(sheet) or {}).get("mapping") or {}


def load_tool_names(home: Optional[Path], cap_dir: Path, runtime: Optional[str]) -> ToolNames:
    """Exit 18 when the sheet carries no `mapping.mcp.tool_name` (the harness has no known
    MCP tool-name pattern)."""
    sheet, mapping = load_sheet(home, cap_dir, runtime,
                                "a {{tool: …}} slot needs the harness's tool-name pattern")
    row = mapping.get("mcp")
    template = row.get("tool_name") if isinstance(row, dict) else None
    if not (isinstance(template, str) and "{server}" in template and "{tool}" in template):
        fail(Exit.SLOT_UNRESOLVABLE,
             f"{sheet}: mapping.mcp has no tool_name — the harness has no known MCP "
             f"tool-name pattern, so a {{{{tool: …}}}} slot cannot resolve")
    sanitize = row.get("sanitize")
    return ToolNames(template, sanitize if isinstance(sanitize, str) else None)


def skill_place(mapping: dict, agent: str, name: str) -> Optional[Path]:
    """Where `agent` reads the skill `name`, from `mapping.skill.where`; None when the sheet
    does not give that place as one path."""
    where = (mapping.get("skill") or {}).get("where")
    if isinstance(where, dict):
        where = where.get("main" if agent == "main" else "agent")
    elif agent != "main":
        where = None
    if not isinstance(where, str):
        return None
    for token, value in (("<installed>", name), ("<installed-name>", name), ("<agent>", agent)):
        where = where.replace(token, value)
    path = Path(where).expanduser()
    return None if "<" in where or not path.is_absolute() else path
