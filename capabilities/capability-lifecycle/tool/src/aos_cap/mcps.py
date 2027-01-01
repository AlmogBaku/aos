"""`mcps:` declarations (CAPABILITY.md = the agent the capability is given to, `main` by
default; an agent's AGENTS.md = that agent only) and the derived rows `manifest` and `mcps`
print. A definition is a mapping (`url` for an HTTP server, `command` for a stdio one) or a
reference `<capability>/<server>` to a server another capability declares at its manifest
level. Values are never interpreted: `${VAR}`, `{{mod: key}}` and `<aos_home>` stay text."""

import re
from pathlib import Path

from .names import resolve_capability

SERVER_RE = re.compile(r"^[a-z0-9]+([-_][a-z0-9]+)*$")
DEFINITION_KEYS = {"url", "command", "args", "env", "headers", "auth"}


def _is_str_map(value) -> bool:
    return isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items())


def definition_errors(defn: dict, where: str) -> list[str]:
    """Why a mapping definition is invalid; `where` prefixes every message."""
    errs = [f"{where}: unknown key '{k}'" for k in defn if k not in DEFINITION_KEYS]
    has_url, has_cmd = "url" in defn, "command" in defn
    if has_url == has_cmd:
        errs.append(f"{where}: exactly one of url (HTTP server) or command (stdio server)")
    for key in ("url", "command"):
        if key in defn and not (isinstance(defn[key], str) and defn[key].strip()):
            errs.append(f"{where}: {key} must be a string")
    if "args" in defn:
        if has_url:
            errs.append(f"{where}: args only with command")
        elif not (isinstance(defn["args"], list) and all(isinstance(a, str) for a in defn["args"])):
            errs.append(f"{where}: args must be a list of strings")
    if "env" in defn:
        if has_url:
            errs.append(f"{where}: env only with command")
        elif not _is_str_map(defn["env"]):
            errs.append(f"{where}: env must map names to strings")
    if "headers" in defn:
        if has_cmd:
            errs.append(f"{where}: headers only with url")
        elif not _is_str_map(defn["headers"]):
            errs.append(f"{where}: headers must map names to strings")
    if "auth" in defn:
        if has_cmd:
            errs.append(f"{where}: auth only with url")
        elif defn["auth"] != "oauth":
            errs.append(f"{where}: auth must be 'oauth'")
    return errs


def mcp_rows(cap_dir: Path, manifest_mcps, agent_mcps: dict, absent: set[str],
             errs: list[str]) -> tuple[list[dict], set[str]]:
    """(rows, referenced capability ids). `agent_mcps` maps agent id -> its raw `mcps`
    (the type of the mapping itself is checked by the caller). Every problem is appended
    to `errs`; a reference to an `absent` capability is skipped; rows are
    `{name, agents, definition, source}`, sorted by name."""
    cap_id = cap_dir.name
    found: dict[str, dict] = {}
    referenced: set[str] = set()
    places = [("CAPABILITY.md", "main", manifest_mcps)] + [
        (f"agents/{a}/AGENTS.md", a, m) for a, m in sorted(agent_mcps.items())]
    for path, agent, declared in places:
        if not isinstance(declared, dict):
            continue
        for name, raw in declared.items():
            where = f"{path}: mcps.{name}"
            if not (isinstance(name, str) and SERVER_RE.match(name)):
                errs.append(f"{where}: server name must be [a-z0-9]+([-_][a-z0-9]+)*")
                continue
            if isinstance(raw, dict):
                bad = definition_errors(raw, where)
                errs.extend(bad)
                if bad:
                    continue
                defn, source = raw, cap_id
            elif isinstance(raw, str) and raw.split("/")[0] in absent:
                continue
            elif isinstance(raw, str):
                resolved = _reference(raw, cap_dir, where, errs)
                if resolved is None:
                    continue
                defn, source = resolved
                referenced.add(source)
            else:
                errs.append(f"{where}: a mapping (url or command) or a "
                            f"<capability>/<server> reference")
                continue
            row = found.get(name)
            if row is None:
                found[name] = {"name": name, "agents": [agent], "definition": defn,
                               "source": source}
            elif row["definition"] != defn or row["source"] != source:
                errs.append(f"{where}: declared twice with different definitions "
                            f"(first in {row['agents'][0]})")
            elif agent not in row["agents"]:
                row["agents"].append(agent)
    rows = []
    for name in sorted(found):
        row = found[name]
        row["agents"] = sorted(set(row["agents"]), key=lambda a: (a != "main", a))
        rows.append(row)
    return rows, referenced


def _reference(ref: str, cap_dir: Path, where: str, errs: list[str]):
    parts = ref.split("/")
    if len(parts) != 2 or not all(SERVER_RE.match(p) for p in parts):
        errs.append(f"{where}: '{ref}' is neither a mapping nor a <capability>/<server> reference")
        return None
    other, server = parts
    if other == cap_dir.name:
        errs.append(f"{where}: '{ref}' names this capability — declare the server here")
        return None
    p_dir, p_mf, _ = resolve_capability(other, cap_dir)
    if p_dir is None:
        errs.append(f"{where}: capability '{other}' has no CAPABILITY.md in personal/ or upstream/")
        return None
    declared = (p_mf or {}).get("mcps")
    defn = declared.get(server) if isinstance(declared, dict) else None
    if not isinstance(defn, dict):
        errs.append(f"{where}: '{other}' declares no manifest-level server '{server}'")
        return None
    return defn, other
