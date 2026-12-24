"""What this household uses and does not own. Capabilities: `outside.py`. Skills: `<aos_home>/vendor` as a skills.sh project.

`.agents/skills/<name>/` holds each skill as its repo ships it, and `skills-lock.json` its repo,
commit and content hash; both are written by the `skills` CLI, pinned here. Every change is made
in `vendor/.staging/`, a copy of `PARTS`, and goes live only by `vendor swap`. Anything else
under `vendor/` is the user's own and is never touched."""

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from .constants import SKILL_NAME_RE
from .errors import Exit, fail
from .rendered import trash

SKILLS_CLI = "npx -y skills@1.10.1"
SKILLS, LOCK = Path(".agents/skills"), "skills-lock.json"
CAPS, CAPS_LOCK = Path("capabilities"), "capabilities-lock.json"
PARTS = (SKILLS, Path(LOCK), CAPS, Path(CAPS_LOCK))
TIMEOUT = 300
# owner/repo/skill, optionally at a branch or tag. A leading `-` or `.` would read as an
# option or a path to the CLI.
_PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
REPO_SKILL = re.compile(rf"^({_PART}/{_PART})/([a-z0-9-]+)(?:@({_PART}(?:/{_PART})*))?$")


def parse_repo_skill(ref) -> Optional[dict]:
    m = REPO_SKILL.match(ref) if isinstance(ref, str) else None
    if m is None or not SKILL_NAME_RE.match(m.group(2)):
        return None
    return {"source": m.group(1), "skill": m.group(2), "ref": m.group(3)}


def vendor_dir(home: Path) -> Path:
    return home / "vendor"


def staging_dir(home: Path) -> Path:
    return vendor_dir(home) / ".staging"


def vendored_dir(home: Path, skill: str) -> Path:
    return vendor_dir(home) / SKILLS / skill


def locked(project: Path) -> dict[str, dict]:
    """{skill: its skills-lock.json entry} of the skills that are really there."""
    try:
        skills = json.loads((project / LOCK).read_text()).get("skills") or {}
    except (OSError, ValueError):
        return {}
    return {n: s for n, s in sorted(skills.items()) if (project / SKILLS / n / "SKILL.md").is_file()}


def run_cli(project: Path, *args: str) -> None:
    """Run the skills CLI in `project`. A failure removes the staging area and exits 30."""
    command = [*shlex.split(os.environ.get("AOS_SKILLS_CLI") or SKILLS_CLI), *args]
    try:
        p = subprocess.run(command, cwd=project, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=TIMEOUT, env={**os.environ, "DISABLE_TELEMETRY": "1"})
        problem = "" if p.returncode == 0 else (p.stdout + p.stderr)[-800:]
    except (OSError, subprocess.TimeoutExpired) as e:
        problem = str(e)
    if problem:
        abandon(project)
        fail(Exit.VENDOR_FAILED, f"`{shlex.join(command)}` failed:\n{problem}")


def abandon(project: Path) -> None:
    if project.name == ".staging":
        shutil.rmtree(project, ignore_errors=True)


def stage(home: Path) -> Path:
    """A fresh `vendor/.staging/`: a copy of what is live."""
    live, staged = vendor_dir(home), staging_dir(home)
    if staged.exists():
        trash(staged)
    for folder, lock in ((SKILLS, LOCK), (CAPS, CAPS_LOCK)):
        (live / folder).mkdir(parents=True, exist_ok=True)      # the gate diffs against it
        shutil.copytree(live / folder, staged / folder, symlinks=True)
        if (live / lock).is_file():
            shutil.copy2(live / lock, staged / lock)
    return staged


def refuse_escapes(staged: Path, *folders: Path) -> None:
    """A third party's symlink out of its own folder would hand an agent a file of the user's."""
    for folder in folders:
        for p in [folder, *folder.rglob("*")]:
            if p.is_symlink() and (p == folder or not p.resolve().is_relative_to(folder.resolve())):
                target = os.readlink(p)
                abandon(staged)
                fail(Exit.STAGED_UNSAFE, f"{p.relative_to(staged)} is a link out of "
                                         f"'{folder.name}' ({target}) — not staged")
