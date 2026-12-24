"""The mechanical render — everything the tool decides — and the rule built on it: a render
differs from it only where the user's prose had to be woven in.

A unit is one rendered folder, `skills/<installed-name>` or `agents/<agent-id>`. A unit is
*adapted* when its SKILL.md declares `metadata.aos.adapt: true` or the user's MOD.md lists it
under `adapt:`. In an adapted unit `adapt` (or the installing agent) edits the body of a `*.md` file;
frontmatter, scripts, the set of files, and every other unit stay as rendered. `swap` checks
that. An adapted unit whose input (source and MOD prose) did not change is not adapted again:
`render` takes the live bodies."""

import hashlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Optional

import yaml

from .constants import LOCK_REL, SOURCE_ROOTS
from .errors import Exit, fail
from .frontmatter import frontmatter_soft
from .lockfile import load_lock, sha256
from .manifest import skill_rows
from .rendered import live_dir
from .sheets import load_tool_names
from .slots import has_tool_slot, resolve_tree
from .values import Mod, fill_tree, load_mod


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


class Package:
    """One capability's source as `render`, `swap` and `record` read it."""

    def __init__(self, cap_dir: Path, home: Optional[Path]):
        self.dir, self.home = cap_dir, home
        self.data, rows = skill_rows(cap_dir)
        self.mod: Mod = load_mod(home, cap_dir.name)
        # unit -> (source folder, the installed skill name or None for an agent)
        self.units: dict[str, tuple[Path, Optional[str]]] = {}
        ids: dict[str, str] = {}
        for r in rows:
            ids[r["id"]] = unit = f"skills/{r['installed_name']}"
            self.units[unit] = (cap_dir / r["path"], r["installed_name"])
        for a in self.data["agents"]:
            ids[f"agents/{a['id']}"] = unit = f"agents/{a['id']}"
            self.units[unit] = (cap_dir / "agents" / a["id"], None)
        unknown = [a for a in self.mod.adapt if a not in ids]
        if unknown:
            fail(Exit.MANIFEST_INVALID,
                 f"{cap_dir.name}: MOD.md `adapt:` names {', '.join(unknown)}, which this "
                 f"capability does not ship (it ships {', '.join(sorted(ids))})")
        self.adapted = {ids[a] for a in self.mod.adapt}
        for unit, (src, installed) in self.units.items():
            meta = (frontmatter_soft(src / "SKILL.md") or {}).get("metadata") if installed else None
            aos = meta.get("aos") if isinstance(meta, dict) else None
            if isinstance(aos, dict) and aos.get("adapt") is True:
                self.adapted.add(unit)

    def write(self, unit: str, dest: Path, harness: Optional[str] = None) -> list[str]:
        """The mechanical render of `unit` at `dest` (which must not exist). Returns the MOD
        keys nothing answers. A slot naming nothing removes the render and exits 18: a
        half-substituted skill would read as complete to the next step."""
        src, installed = self.units[unit]
        # Bytecode is regenerated where the render runs, never shipped — and the gate hides
        # it. An agent's render leaves its private `skills/` behind: those render as skills.
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copytree(src, dest, ignore=ignore if installed else (
            lambda d, names: set(ignore(d, names)) | ({"skills"} if Path(d) == src else set())))
        if installed:
            stamp_render(dest / "SKILL.md", installed,
                         f"{self.dir.name}@{self.data.get('version')}")
        # Values first: the name pass below unescapes every `\{{…}}`, after which an escaped
        # example would look like a slot.
        unfilled = fill_tree(dest, self.home, self.mod)
        tool_names = None
        if has_tool_slot(dest):
            try:
                tool_names = load_tool_names(self.home, self.dir, harness)
            except SystemExit:
                shutil.rmtree(dest, ignore_errors=True)
                raise
        errors = resolve_tree(dest, self.dir, self.data, tool_names)
        if errors:
            shutil.rmtree(dest, ignore_errors=True)
            for e in errors:
                print(f"aos-cap: render: {e}", file=sys.stderr)
            fail(Exit.SLOT_UNRESOLVABLE,
                 f"{self.dir.name}:{unit}: {len(errors)} unresolvable name slot(s) — the render "
                 f"was removed. Fix the slot in the package (a skill/agent id it names must be "
                 f"shipped; a cross-capability slot needs `<cap>/<id>`).")
        return unfilled

    def digest(self, unit: str, rendered: Path) -> str:
        """What an adaptation of `unit` depends on: its mechanical render and the MOD prose.
        The version in the origin stamp is left out — a release that did not touch the skill
        changes nothing in it."""
        h = hashlib.sha256(self.mod.body.encode())
        stamp = f"{self.dir.name}@{self.data.get('version')}".encode()
        for f in _files(rendered):
            h.update(b"\0" + os.fsencode(f) + b"\0"
                     + (rendered / f).read_bytes().replace(stamp, self.dir.name.encode()))
        return h.hexdigest()

    def reuse(self, unit: str, dest: Path) -> bool:
        """Take the live bodies when `unit` was adapted from this same input and nobody
        edited it since."""
        if self.home is None or not (self.home / LOCK_REL).is_file():
            return False
        entry = load_lock(self.home)["installs"].get(self.dir.name) or {}
        live = live_dir(self.home, self.dir.name) / unit
        if (entry.get("adapted") or {}).get(unit) != self.digest(unit, dest) or not live.is_dir():
            return False
        files, recorded = _files(live), entry.get("artifacts") or {}
        if files != _files(dest) or any(
                recorded.get(str((live / f).resolve())) != sha256(live / f) for f in files):
            return False
        for f in files:
            if f.suffix == ".md":
                (dest / f).write_text(split(dest / f)[0] + split(live / f)[1])
        return True


def _files(root: Path) -> list[Path]:
    return sorted(p.relative_to(root) for p in root.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")


def same_tree(a: Path, b: Path) -> bool:
    return _files(a) == _files(b) and all((a / f).read_bytes() == (b / f).read_bytes()
                                          for f in _files(a))


def split(path: Path) -> tuple[str, str]:
    """(frontmatter block with its fences, body), byte-exact."""
    text = path.read_text()
    m = re.search(r"^---[^\S\n]*(\n|\Z)", text[4:], flags=re.M) if text.startswith("---\n") else None
    return (text[:4 + m.end()], text[4 + m.end():]) if m else ("", text)


def source_dir(home: Path, cap_id: str, root: Optional[str] = None) -> Optional[Path]:
    """The capability's source: `root` when given, else the recorded root, then the
    source roots in order."""
    if root is None and (home / LOCK_REL).is_file():
        root = (load_lock(home)["installs"].get(cap_id) or {}).get("source_root")
    for root in (root, *SOURCE_ROOTS):
        d = home / str(root) / "capabilities" / cap_id
        if root and (d / "CAPABILITY.md").is_file():
            return d.resolve()
    return None


def edits_outside_adapt(package: Package, staged: Path) -> list[str]:
    """Every staged file that differs from the mechanical render where it may not."""
    out: list[str] = []
    with tempfile.TemporaryDirectory(prefix="aos-cap-") as tmp:
        for unit, _ in sorted(package.units.items()):
            got = staged / unit
            if not got.is_dir():
                continue
            want = Path(tmp) / unit
            want.parent.mkdir(exist_ok=True)
            package.write(unit, want)
            adapted = unit in package.adapted
            for f in sorted(set(_files(got)) ^ set(_files(want))):
                out.append(f"{unit}/{f}: " + ("not in the package" if (got / f).exists()
                                              else "missing"))
            for f in sorted(set(_files(got)) & set(_files(want))):
                a, b = got / f, want / f
                if a.read_bytes() == b.read_bytes():
                    continue
                if not adapted:
                    out.append(f"{unit}/{f}: edited, and the unit is not marked adapt")
                elif f.suffix != ".md":
                    out.append(f"{unit}/{f}: only a *.md body is adapted")
                elif split(a)[0] != split(b)[0]:
                    out.append(f"{unit}/{f}: frontmatter is never adapted")
        known = {u.split("/")[0] for u in package.units}
        for kind in sorted(known):
            for d in sorted((staged / kind).iterdir()) if (staged / kind).is_dir() else []:
                if f"{kind}/{d.name}" not in package.units:
                    out.append(f"{kind}/{d.name}: not in the package")
    return out


def adapted_digests(package: Package) -> dict[str, str]:
    """{adapted unit: digest} for the units that are live — what `record` keeps."""
    out = {}
    with tempfile.TemporaryDirectory(prefix="aos-cap-") as tmp:
        for unit in sorted(package.adapted):
            if (live_dir(package.home, package.dir.name) / unit).is_dir():
                dest = Path(tmp) / unit
                dest.parent.mkdir(exist_ok=True)
                package.write(unit, dest)
                out[unit] = package.digest(unit, dest)
    return out


__all__ = ["Package", "stamp_render", "source_dir", "edits_outside_adapt", "adapted_digests",
           "same_tree", "split"]
