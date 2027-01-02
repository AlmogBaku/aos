"""Capabilities from other people's repos: `owner/repo/capability[@ref]`.

Each is one folder, copied from `capabilities/<id>/` of its repo to `<aos_home>/vendor/
capabilities/<id>/`, the household's third source root; `capabilities-lock.json` beside it holds
the repo, ref and commit. From there it renders, installs and upgrades like any other. The full
name is written once, in `depends.capabilities`; everywhere else the capability goes by its id,
which one household gives to one capability. A repo the household has cloned as `upstream/` or
`personal/` is used in place. Changes are staged with the third-party skills (`vendor.py`)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from .constants import SKILL_NAME_RE, SOURCE_ROOTS
from .errors import Exit, fail
from .frontmatter import frontmatter_soft
from .vendor import CAPS, CAPS_LOCK, TIMEOUT, abandon, parse_repo_skill, refuse_escapes, vendor_dir

GIT_BASE = "https://github.com/"
_GITHUB = re.compile(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$")


def parse_repo_capability(ref) -> Optional[dict]:
    p = parse_repo_skill(ref)       # the same three parts; only the place it is written differs
    return p and {"source": p["source"], "id": p["skill"], "ref": p["ref"]}


def locked_capabilities(project: Path) -> dict[str, dict]:
    """{id: {source, ref, commit}} of the capabilities that are really there."""
    try:
        caps = json.loads((project / CAPS_LOCK).read_text())
    except (OSError, ValueError):
        return {}
    return {n: c for n, c in sorted(caps.items()) if (project / CAPS / n / "CAPABILITY.md").is_file()}


def write_capability_lock(project: Path, caps: dict[str, dict]) -> None:
    (project / CAPS_LOCK).write_text(json.dumps(caps, indent=2, sort_keys=True) + "\n")


def source_of(cap_dir: Path) -> Optional[str]:
    """`owner/repo` a capability folder comes from: the lock beside it, else the clone's origin."""
    root = cap_dir.parents[1]
    if (root / CAPS_LOCK).is_file():
        return (locked_capabilities(root).get(cap_dir.name) or {}).get("source")
    p = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                       capture_output=True, text=True)
    m = _GITHUB.search(p.stdout.strip())
    return m.group(1) if m else None


def same_repo(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a and b) and a.lower() == b.lower()


def _held(home: Path, cap_id: str) -> Optional[Path]:
    return next((d for d in (home / r / "capabilities" / cap_id for r in SOURCE_ROOTS)
                 if (d / "CAPABILITY.md").is_file()), None)


def missing(home: Path, wanted: dict) -> bool:
    """Does this have to be downloaded? The same id from elsewhere is a collision (17)."""
    held = _held(home, wanted["id"])
    if held is None:
        return True
    if not same_repo(source_of(held), wanted["source"]):
        fail(Exit.NAME_COLLISION, f"the household already has a capability '{wanted['id']}' at "
                                  f"{held} — {wanted['source']} ships another one")
    return False


def _fronts(cap_dir: Path) -> list[dict]:
    return [frontmatter_soft(p) or {} for p in
            [cap_dir / "CAPABILITY.md", *sorted(cap_dir.glob("agents/*/AGENTS.md"))]]


def needs(cap_dir: Path) -> list[str]:
    """Every capability the package names: `depends.capabilities` as written, then the ids its
    `skills:` and `mcps:` references imply, without the preferred ones.
    Read loosely; `manifest` is what validates."""
    fronts = _fronts(cap_dir)
    depends = fronts[0].get("depends")
    names = depends.get("capabilities") if isinstance(depends, dict) else None
    out = [str(n) for n in names] if isinstance(names, list) else []
    preferred = depends.get("preferred") if isinstance(depends, dict) else None
    skip = {str(n).split("@")[0].split("/")[-1]
            for n in (preferred if isinstance(preferred, list) else [])}
    for front in fronts:
        skills, mcps = front.get("skills"), front.get("mcps")
        refs = [*(skills if isinstance(skills, list) else []),
                *(mcps.values() if isinstance(mcps, dict) else [])]
        out += [r.split("/")[0] for r in refs if isinstance(r, str) and r.count("/") == 1
                and r.split("/")[0] not in skip]
    return list(dict.fromkeys(out))


def _fetch(source: str, ref: Optional[str], into: Path) -> str:
    """Check `source` out at `ref` (a branch, a tag or a full commit; default: its default
    branch) and return the commit. Only `capabilities/` is downloaded: the repo can be a large one
    that ships a capability beside its own work. A server that cannot filter sends the rest too."""
    url = (os.environ.get("AOS_GIT_BASE") or GIT_BASE) + source
    into.mkdir()
    out = ""
    for args in (["init", "-q"], ["remote", "add", "origin", url],
                 ["sparse-checkout", "set", "--no-cone", "/capabilities/"],
                 ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", ref or "HEAD"],
                 ["checkout", "-q", "FETCH_HEAD"], ["rev-parse", "HEAD"]):
        try:
            p = subprocess.run(["git", *args], cwd=into, stdin=subprocess.DEVNULL, text=True,
                               capture_output=True, timeout=TIMEOUT,
                               env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            problem = "" if p.returncode == 0 else p.stderr[-800:] or "failed"
            out = p.stdout.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            problem = str(e)
        if problem:
            fail(Exit.VENDOR_FAILED, f"cannot download {source}{'@' + ref if ref else ''}: {problem}")
    return out


def stage_capabilities(home: Path, staged: Path, wanted: list[dict]) -> None:
    """Copy each wanted capability, and each one it needs that the household lacks, into
    `staged`. An id is looked for in the household, then in the repo that named it."""
    lock, taken, repos = locked_capabilities(vendor_dir(home)), {}, {}
    queue = list(wanted)
    try:
        with tempfile.TemporaryDirectory(prefix="aos-cap-") as tmp:
            while queue:
                w = queue.pop(0)
                cap_id, source, ref = w["id"], w["source"], w["ref"]
                if cap_id in taken:
                    if not same_repo(taken[cap_id], source):
                        fail(Exit.NAME_COLLISION, f"two repos ship a capability '{cap_id}': "
                                                  f"{taken[cap_id]} and {source}")
                    continue
                taken[cap_id] = source
                key = (source.lower(), ref)
                if key not in repos:
                    repo = Path(tmp).resolve() / str(len(repos))
                    repos[key] = (repo, _fetch(source, ref, repo))
                repo, commit = repos[key]
                src, dest = repo / "capabilities" / cap_id, staged / CAPS / cap_id
                if not (src / "CAPABILITY.md").is_file() or src.resolve() != src:
                    fail(Exit.VENDOR_FAILED, f"{source} has no capabilities/{cap_id}/CAPABILITY.md")
                shutil.rmtree(dest, ignore_errors=True)
                shutil.copytree(src, dest, symlinks=True,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                refuse_escapes(staged, dest)
                lock[cap_id] = {"source": source, "ref": ref, "commit": commit}
                for name in needs(dest):
                    full = parse_repo_capability(name)
                    if full:
                        if missing(home, full):
                            queue.append(full)
                    elif SKILL_NAME_RE.match(name) and _held(home, name) is None and (
                            repo / "capabilities" / name).is_dir():
                        queue.append({"id": name, "source": source, "ref": ref})
        write_capability_lock(staged, lock)
    except BaseException:
        abandon(staged)
        raise


def brings(cap_dir: Path) -> list[str]:
    """What the package would put to work, for the review: its agents, cron jobs, MCP servers,
    tool, and every file that is not prose."""
    fronts = _fronts(cap_dir)
    cron = fronts[0].get("cron")
    out = [f"agent: {p.parent.name}" for p in sorted(cap_dir.glob("agents/*/AGENTS.md"))]
    out += [f"cron: {c.get('id')} runs {c.get('exec') or 'agent ' + str(c.get('agent'))}"
            for c in (cron if isinstance(cron, list) else []) if isinstance(c, dict)]
    out += [f"mcp server: {name}" for f in fronts if isinstance(f.get("mcps"), dict) for name in f["mcps"]]
    if (cap_dir / "tool").is_dir():
        out.append("tool: tool/ (installed as a command)")
    out += [f"not prose: {rel}" for p in sorted(cap_dir.rglob("*"))
            if not p.is_dir() and p.suffix != ".md"
            and (rel := p.relative_to(cap_dir)).parts[0] != "tool"]
    return out
