"""CAPABILITY.md validation (§2.2) — the one place that decides whether a package is
well-formed. Every check appends to one `errs` list and the whole list is printed
before exit 12, because an installer fixing a manifest wants every problem at once,
not the first one. Skills and agents are discovered by presence, never declared: the
placement (`skill_rows`), the agent list (`agent_rows`) and the cross-capability grants
(`uses_rows`) are all derived from the tree and from each `AGENTS.md`'s `skills:` list."""

import sys
from pathlib import Path

from .constants import (
    AGENT_KEYS, CAPABILITY_TAGS, CRON5, DEGRADED, HOST_FEATURES, HOST_LEVELS, KB_KEYS,
    CRON_KEYS, LOCK_REL, MANIFEST_KEYS, SEMVER, SKILL_NAME_RE, SKILL_PREFIX_RE,
)
from .errors import Exit, fail
from .frontmatter import frontmatter, frontmatter_body, frontmatter_soft
from .names import (
    declared_agent_ids, discovered_skills, effective_prefix, installed_name, name_errors,
    household_of, resolve_capability,
)
from .lockfile import load_lock
from .mcps import mcp_rows
from .outside import parse_repo_capability, same_repo, source_of
from .vendor import parse_repo_skill


def validated_manifest(cap_dir: Path) -> dict:
    # resolve() so a relative invocation (`aos-cap skills .`) still has a directory name
    # to compare `id` against — the contract's commands are written with <cap-dir> paths.
    cap_dir = Path(cap_dir).resolve()
    mf = cap_dir / "CAPABILITY.md"
    if not mf.is_file():
        fail(Exit.MANIFEST_INVALID, f"{cap_dir}: no CAPABILITY.md")
    data = frontmatter(mf)
    errs: list[str] = []
    for key in data:
        if key not in MANIFEST_KEYS and not str(key).startswith("x-"):
            errs.append(f"unknown key '{key}' (rule of two; x-* is the extension namespace)")
    if data.get("id") != cap_dir.name:
        errs.append(f"id '{data.get('id')}' must equal the directory name '{cap_dir.name}'")
    if not isinstance(data.get("version"), str) or not SEMVER.match(data.get("version", "")):
        errs.append(f"version '{data.get('version')}' must be MAJOR.MINOR.PATCH")
    tags = data.get("tags")
    if not isinstance(tags, list) or not tags or not set(tags) <= CAPABILITY_TAGS:
        errs.append(f"tags {tags!r} must be a non-empty subset of {sorted(CAPABILITY_TAGS)}")
    if not isinstance(data.get("summary"), str) or not data.get("summary", "").strip():
        errs.append("summary must be a non-empty string")

    depends = data.get("depends") or {}
    if not isinstance(depends, dict):
        errs.append("depends must be a mapping")
        depends = {}
    for key in depends:
        if key not in ("capabilities", "preferred", "host"):
            errs.append(f"depends: unknown key '{key}'")
    host = depends.get("host") or {}
    if not isinstance(host, dict):
        errs.append("depends.host must be a mapping")
        host = {}
    for feat, level in host.items():
        if feat not in HOST_FEATURES:
            errs.append(f"depends.host: unknown feature '{feat}'")
        if level not in HOST_LEVELS:
            errs.append(f"depends.host.{feat}: level '{level}' not in {sorted(HOST_LEVELS)}")

    mcps = data.get("mcps")
    if mcps is not None and not isinstance(mcps, dict):
        errs.append("mcps must be a mapping")

    # `main` is the harness's shared agent, which every capability may name; the rest are
    # this package's own, found by presence — one scan, in names.py, serves this check and
    # slot resolution alike.
    agent_names = {"main"} | declared_agent_ids(cap_dir)
    dep_ids: set[str] = set()
    for dep in (depends.get("capabilities") or []):
        full = parse_repo_capability(dep)
        dep_ids.add(full["id"] if full else str(dep))
        dep_dir, _, _ = resolve_capability(full["id"] if full else str(dep), cap_dir)
        if full and dep_dir is None:
            errs.append(f"depends.capabilities: '{dep}' is not downloaded "
                        f"(`aos-cap vendor stage {cap_dir}`)")
        elif full and household_of(cap_dir) and not same_repo(source_of(dep_dir), full["source"]):
            errs.append(f"depends.capabilities: '{dep}': the household's '{full['id']}' comes "
                        f"from {source_of(dep_dir) or dep_dir}")
        elif dep_dir is None:
            errs.append(f"depends.capabilities: '{dep}' has no capabilities/{dep}/CAPABILITY.md "
                        f"in personal/ or upstream/")
    preferred = _preferred_rows(cap_dir, depends.get("preferred"), dep_ids, errs)
    absent = {p["id"] for p in preferred if not p["installed"]}
    if not (cap_dir / "README.md").is_file():
        errs.append("README.md is required")
    if (cap_dir / "ONBOARDING.md").is_file() and not (cap_dir / "MOD.example.md").is_file():
        errs.append("ONBOARDING.md without MOD.example.md (presence-paired)")
    seen_cron = set()
    for s in data.get("cron") or []:
        if not isinstance(s, dict):
            errs.append(f"cron: entry {s!r} must be a mapping")
            continue
        for key in s:
            if key not in CRON_KEYS:
                errs.append(f"cron[{s.get('id')}]: unknown key '{key}'")
        sid = s.get("id")
        if sid in seen_cron:
            errs.append(f"cron: duplicate id '{sid}'")
        seen_cron.add(sid)
        if not CRON5.match(str(s.get("expr", ""))):
            errs.append(f"cron[{sid}]: expr '{s.get('expr')}' is not 5-field")
        if sid is None:
            errs.append("cron: every entry requires an id")
        has_exec = "exec" in s
        has_agent = "agent" in s or "prompt_ref" in s
        if has_exec == has_agent:
            errs.append(f"cron[{sid}]: exactly one of exec | agent+prompt_ref")
        if has_agent:
            if s.get("agent") not in agent_names:
                errs.append(f"cron[{sid}]: agent '{s.get('agent')}' is not main or a declared agent")
            pref = s.get("prompt_ref")
            if not pref:
                errs.append(f"cron[{sid}]: agent form requires prompt_ref")
            elif not (cap_dir / str(pref)).is_file():
                errs.append(f"cron[{sid}]: prompt_ref '{pref}' does not resolve in the capability")
        if has_exec:
            first = str(s.get("exec", "")).split()[0] if str(s.get("exec", "")).strip() else ""
            if "/" in first and not (cap_dir / first).is_file():
                errs.append(f"cron[{sid}]: exec path '{first}' does not resolve in the capability")
        if s.get("degraded") is None:
            errs.append(f"cron[{sid}]: degraded is required (manual|skip|inline)")
        elif s["degraded"] not in DEGRADED:
            errs.append(f"cron[{sid}]: degraded '{s['degraded']}' not in {sorted(DEGRADED)}")

    # Absent or empty means "default to the capability id" (§2.2), so only a non-empty
    # value is held to the format.
    prefix_declared = data.get("skill_prefix")
    if isinstance(prefix_declared, str) and prefix_declared.strip():
        if not SKILL_PREFIX_RE.match(prefix_declared):
            errs.append(f"skill_prefix '{prefix_declared}' must be [a-z0-9-] ending in a hyphen "
                        f"(e.g. 'capability-'); omit it to default to '<id>-'")
    elif prefix_declared is not None and not isinstance(prefix_declared, str):
        errs.append(f"skill_prefix must be a string (got {prefix_declared!r})")
    prefix = effective_prefix(data, cap_dir.name)

    skills = _skill_rows(cap_dir, prefix, errs)
    agents, uses, listed = _agent_rows(cap_dir, prefix, skills, absent, errs)
    vendored = _vendored_rows(cap_dir, skills, uses, listed, errs)

    mcps, mcp_caps = mcp_rows(cap_dir, data.get("mcps"),
                              {a["id"]: a["mcps"] for a in agents if "mcps" in a}, absent, errs)

    kb = data.get("kb") or {}
    if not isinstance(kb, dict):
        errs.append("kb must be a mapping")
        kb = {}
    for key in kb:
        if key not in KB_KEYS:
            errs.append(f"kb: unknown key '{key}'")
    for zone in (kb.get("zones") or []):
        if not isinstance(zone, dict):
            errs.append(f"kb.zones: entry {zone!r} must be a mapping")
            continue
        for key in zone:
            if key not in ("path", "owner_agent"):
                errs.append(f"kb.zones: unknown key '{key}'")
        if zone.get("owner_agent") and zone["owner_agent"] not in agent_names:
            errs.append(f"kb.zones: owner_agent '{zone['owner_agent']}' is not main or a declared agent")

    if errs:
        for e in errs:
            print(f"aos-cap: manifest: {e}", file=sys.stderr)
        sys.exit(Exit.MANIFEST_INVALID)
    requires = sorted((dep_ids | {u["capability"] for u in uses} | mcp_caps)
                      - {p["id"] for p in preferred})
    return {**data, "skills": skills, "agents": agents, "uses": uses, "mcps": mcps,
            "vendored": vendored, "requires": requires, "preferred": preferred}


def _preferred_rows(cap_dir: Path, declared, required: set[str], errs: list[str]) -> list[dict]:
    """[{id, name, installed}] for `depends.preferred`, `name` as written. Installed is the
    lockfile's word: a source nobody installed has no render to link. In no household, a
    sibling directory counts. While one is not installed, every line that names it is left out."""
    if declared is not None and not isinstance(declared, list):
        errs.append("depends.preferred must be a list")
        return []
    home = household_of(cap_dir)
    installs = load_lock(home)["installs"] if home and (home / LOCK_REL).is_file() else {}
    rows: dict[str, dict] = {}
    for dep in declared or []:
        full = parse_repo_capability(dep)
        cap_id = full["id"] if full else str(dep)
        where = f"depends.preferred: '{dep}'"
        if not SKILL_NAME_RE.match(cap_id):
            errs.append(f"{where} is not <capability> or <owner>/<repo>/<capability>[@<tag>]")
        elif cap_id == cap_dir.name:
            errs.append(f"{where} names this capability")
        elif cap_id in required or cap_id in rows:
            errs.append(f"{where} is already in depends")
        else:
            found, _, _ = resolve_capability(cap_id, cap_dir)
            installed = found is not None and (home is None or cap_id in installs)
            if installed and home and full and not same_repo(source_of(found), full["source"]):
                installed = False       # another repo's capability of the same name
            rows[cap_id] = {"id": cap_id, "name": str(dep), "installed": installed}
    return list(rows.values())


def _skill_rows(cap_dir: Path, prefix: str, errs: list[str]) -> list[dict]:
    """Every discovered skill as {id, installed_name, agents, path}. A root skill belongs to
    `main` plus each own agent that lists it; an agent-private skill to that agent alone.
    Ids are unique across the whole package."""
    rows: list[dict] = []
    seen: dict[str, str] = {}
    for sid, path in discovered_skills(cap_dir):
        if sid in seen:
            errs.append(f"skills: id '{sid}' is shipped twice: {seen[sid]} and {path}")
            continue
        seen[sid] = path
        if not SKILL_NAME_RE.match(sid):
            errs.append(f"skills[{sid!r}]: id must be [a-z0-9-], no leading/trailing/double hyphens")
            continue
        # The installed name is the shipped identity — it carries the spec's limits.
        errs.extend(name_errors(installed_name(cap_dir.name, prefix, sid),
                                f"skills[{sid}]: installed name"))
        private_to = path.split("/")[1] if path.startswith("agents/") else None
        rows.append({"id": sid,
                     "installed_name": installed_name(cap_dir.name, prefix, sid),
                     "agents": [private_to] if private_to else ["main"],
                     "path": path})
    return rows


def _agent_rows(cap_dir: Path, prefix: str, skills: list[dict], absent: set[str],
                errs: list[str]) -> tuple[list[dict], list[dict], dict[str, list[str]]]:
    """(agent rows, uses rows, {agent: its `owner/repo/skill` lines}). Validates each `agents/<agent>/AGENTS.md`, resolves its
    `skills:` references, and grants root skills to the agents that list them (mutating
    `skills`' `agents`). A line that names an `absent` capability is skipped."""
    agents_dir = cap_dir / "agents"
    if agents_dir.is_dir():
        for child in sorted(agents_dir.iterdir()):
            if child.is_dir() and not (child / "AGENTS.md").is_file():
                errs.append(f"agents/{child.name}: no AGENTS.md — an agent is "
                            f"agents/<name>/AGENTS.md")
            elif child.is_file() and child.name.endswith(".agent.yaml"):
                errs.append(f"agents/{child.name}: an agent is agents/<name>/AGENTS.md")
    root = {r["id"]: r for r in skills if r["path"].startswith("skills/")}
    private = {r["id"]: r["path"].split("/")[1] for r in skills if r["path"].startswith("agents/")}
    rows: list[dict] = []
    grants: dict[tuple[str, str], list[str]] = {}
    listed: dict[str, list[str]] = {}
    for agent_id in sorted(declared_agent_ids(cap_dir)):
        path = f"agents/{agent_id}/AGENTS.md"
        fm, body = frontmatter_body(cap_dir / path)
        for key in fm:
            if key not in AGENT_KEYS and not str(key).startswith("x-"):
                errs.append(f"{path}: unknown key '{key}' (x-* is the extension namespace)")
        if not body.strip():
            errs.append(f"{path}: the body is the agent's system prompt and must not be empty")
        if fm.get("mcps") is not None and not isinstance(fm["mcps"], dict):
            errs.append(f"{path}: mcps must be a mapping")
        errs.extend(name_errors(installed_name(cap_dir.name, prefix, agent_id),
                                f"agents[{agent_id}]: installed name"))
        refs = fm.get("skills")
        if refs is not None and not isinstance(refs, list):
            errs.append(f"{path}: skills must be a list")
            refs = []
        seen: set = set()
        for ref in refs or []:
            where = f"{path}: skills entry {ref!r}"
            bad = f"{where}: this reference form is not supported (use <skill-id>, <capability>/<skill-id> or <owner>/<repo>/<skill>[@<tag>])"
            parts = ref.split("/") if isinstance(ref, str) else []
            if parse_repo_skill(ref) and ref not in seen:
                seen.add(ref)
                listed.setdefault(agent_id, []).append(ref)
                continue
            if (not isinstance(ref, str) or ref in seen or len(parts) > 2
                    or not all(SKILL_NAME_RE.match(p) for p in parts)):
                errs.append(bad)
                continue
            seen.add(ref)
            if len(parts) == 1:
                if ref in root:
                    root[ref]["agents"].append(agent_id)
                elif ref in private:
                    errs.append(f"{where}: '{ref}' is private to agent '{private[ref]}' "
                                f"— private skills need no line, and only root skills can be granted")
                else:
                    errs.append(f"{where}: this capability ships no root skill '{ref}'")
                continue
            cap_id, skill_id = parts
            if cap_id == cap_dir.name:
                errs.append(f"{where}: names this capability — use '{skill_id}'")
                continue
            if cap_id in absent:
                continue
            p_dir, p_mf, _ = resolve_capability(cap_id, cap_dir)
            if p_dir is None:
                errs.append(f"{where}: capability '{cap_id}' has no CAPABILITY.md in "
                            f"personal/ or upstream/")
            elif not (p_dir / "skills" / skill_id / "SKILL.md").is_file():
                errs.append(f"{where}: '{cap_id}' ships no root skill '{skill_id}'")
            else:
                grants.setdefault((cap_id, skill_id), []).append(agent_id)
        row = {"id": agent_id, "installed_name": installed_name(cap_dir.name, prefix, agent_id)}
        row.update({k: fm[k] for k in ("model_class", "tools", "workspace", "mcps") if k in fm})
        rows.append(row)
    for r in skills:
        if r["id"] in root:
            r["agents"] = ["main"] + sorted(set(r["agents"]) - {"main"})
    uses = []
    for (cap_id, skill_id), who in sorted(grants.items()):
        p_dir, p_mf, _ = resolve_capability(cap_id, cap_dir)
        uses.append({"capability": cap_id, "skill": skill_id, "agents": who,
                     "installed_name": installed_name(
                         p_dir.name, effective_prefix(p_mf or {}, p_dir.name), skill_id)})
    return rows, uses, listed


def _vendored_rows(cap_dir: Path, skills: list[dict], uses: list[dict],
                   listed: dict[str, list[str]], errs: list[str]) -> list[dict]:
    """[{source, skill, ref, agents, by}] — the third-party skills this capability needs: an
    agent's own lines, and what a skill names in `metadata.aos.requires`, for every agent that
    skill lands on (another capability's skill included). `by` is the installed names of the
    root skills that need it: who holds those is the lockfile's answer, not the manifest's."""
    found: dict[str, dict] = {}

    def need(ref, agents: list[str], where: str, by: str | None = None) -> None:
        parsed = parse_repo_skill(ref)
        if parsed is None:
            errs.append(f"{where}: {ref!r} is not <owner>/<repo>/<skill>[@<tag>]")
            return
        row = found.setdefault(parsed["skill"], {**parsed, "agents": [], "by": []})
        if (row["source"].lower(), row["ref"]) != (parsed["source"].lower(), parsed["ref"]):
            errs.append(f"{where}: '{parsed['skill']}' is also named from {row['source']}"
                        f"{'@' + row['ref'] if row['ref'] else ''} — one skill name, one source")
        row["agents"] += [a for a in agents if a not in row["agents"]]
        if by and by not in row["by"]:
            row["by"].append(by)

    for agent, refs in listed.items():
        for ref in refs:
            need(ref, [agent], f"agents/{agent}/AGENTS.md: skills entry")
    folders = [(cap_dir / r["path"], r["agents"],
                r["installed_name"] if "main" in r["agents"] else None) for r in skills]
    for u in uses:
        p_dir, _, _ = resolve_capability(u["capability"], cap_dir)
        folders.append((p_dir / "skills" / u["skill"], u["agents"], None))
    for folder, agents, by in folders:
        meta = (frontmatter_soft(folder / "SKILL.md") or {}).get("metadata")
        aos = meta.get("aos") if isinstance(meta, dict) else None
        requires = aos.get("requires") if isinstance(aos, dict) else None
        if requires is not None and not isinstance(requires, list):
            errs.append(f"{folder.name}: metadata.aos.requires must be a list")
            continue
        for ref in requires or []:
            need(ref, agents, f"{folder.name}: metadata.aos.requires", by)
    return sorted(found.values(), key=lambda r: (r["source"], r["skill"]))


def skill_rows(cap_dir: Path) -> tuple[dict, list[dict]]:
    """(manifest, [{id, installed_name, agents, path}]) for a validated capability."""
    data = validated_manifest(cap_dir)
    return data, data["skills"]


def agent_rows(cap_dir: Path) -> tuple[dict, list[dict]]:
    """(manifest, [{id, installed_name}]) — the agent twin of `skill_rows`. A capability
    with no `agents/` directory gets an empty list, which is the common case and not an
    error."""
    data = validated_manifest(cap_dir)
    return data, [{"id": a["id"], "installed_name": a["installed_name"]} for a in data["agents"]]


def uses_rows(cap_dir: Path) -> tuple[dict, list[dict]]:
    """(manifest, [{capability, skill, agents, installed_name}]) — the installer's join.

    Each row is a provider's root skill under the name the PROVIDER installs it as, to be
    linked into every listed agent of this capability and recorded under this capability
    (the lockfile's `uses_links`)."""
    data = validated_manifest(cap_dir)
    return data, data["uses"]
