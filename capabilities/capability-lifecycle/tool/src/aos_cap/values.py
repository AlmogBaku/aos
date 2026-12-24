"""The user's side of a render: the capability's MOD.md, and the two values the tool fills
from it with no judgment — `{{mod: <key>}}` from the typed answers and `<aos_home>` as the
household's absolute path. A leading backslash keeps either one literal, the rule every slot
follows. A `templates/` folder is material a skill generates something else from, so nothing
is filled there.

MOD.md may also list, under `adapt:`, the skills (`<skill-id>`) and agents
(`agents/<agent-id>`) its prose statements change; those are the only renders the installing
agent edits (`mechanical.py`)."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .errors import Exit, fail
from .frontmatter import frontmatter_body

MOD_SLOT = re.compile(r"(?<!\\)\{\{mod:\s*([A-Za-z0-9_.-]+)\s*\}\}")
HOME_SLOT = re.compile(r"(?<!\\)<aos_home>")
# capability-lifecycle's interview is the global one, so its overlay is the root MOD.md.
ROOT_MOD_CAPABILITY = "capability-lifecycle"


@dataclass
class Mod:
    answers: dict = field(default_factory=dict)
    body: str = ""
    adapt: list = field(default_factory=list)


def load_mod(home: Optional[Path], cap_id: str) -> Mod:
    if home is None:
        return Mod()
    path = home / "personal" / "MOD.md" if cap_id == ROOT_MOD_CAPABILITY else (
        home / "personal" / "capabilities" / cap_id / "MOD.md")
    if not path.is_file():
        return Mod()
    text = path.read_text()
    if not text.startswith("---\n"):
        return Mod(body=text.strip())
    data, body = frontmatter_body(path)
    answers, adapt = data.get("answers") or {}, data.get("adapt") or []
    if not isinstance(answers, dict):
        fail(Exit.MANIFEST_INVALID, f"{path}: answers must be a mapping")
    if not isinstance(adapt, list) or not all(isinstance(a, str) for a in adapt):
        fail(Exit.MANIFEST_INVALID, f"{path}: adapt must be a list of <skill-id> or "
                                    f"agents/<agent-id>")
    return Mod(answers, body.strip(), adapt)


def _shown(value) -> Optional[str]:
    """The answer as prose, or None for one that is not a plain value (a secret's
    `{store, key}` reference is never written into a render)."""
    if value is None or isinstance(value, dict):
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def fill_tree(root: Path, home: Optional[Path], mod: Mod) -> list[str]:
    """Fill every `*.md` under `root` in place; the keys left unfilled, sorted. With no
    household only the escapes are resolved."""
    unfilled: set[str] = set()

    def answer(m: "re.Match[str]") -> str:
        shown = _shown(mod.answers.get(m.group(1)))
        if shown is None:
            unfilled.add(m.group(1))
            return m.group(0)
        return shown

    for path in sorted(root.rglob("*.md")):
        if path.is_symlink() or not path.is_file() or (
                "templates" in path.relative_to(root).parts[:-1]):
            continue
        text = path.read_text()
        out = MOD_SLOT.sub(answer, text)
        if home is not None:
            out = HOME_SLOT.sub(lambda _: str(home.absolute()), out)
        out = out.replace("\\<aos_home>", "<aos_home>")
        if out != text:
            path.write_text(out)
    return sorted(unfilled)
