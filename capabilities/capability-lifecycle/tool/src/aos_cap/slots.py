"""{{skill:}}, {{agent:}} and {{tool:}} slot resolution — §2.5's computed names, applied to prose.

Installed names are COMPUTED, so shipped prose carries a slot, never a literal:
`{{skill: <id>}}` / `{{agent: <id>}}` for this capability's own, `{{skill: <cap>/<id>}}`
for another capability's. Agents share the capability's `skill_prefix`.

This is the DETERMINISTIC half of replacement. The other half is agentic: a user writing
"use the route skill" in their MOD.md has no slot to match, and the transform resolves that
while weaving. Neither half handles the other's case, by design.

Deliberately NOT the {{mod}} rule: an unresolved {{mod}} slot is left intact by contract
(the agentic transform fills it later), while an unresolvable slot here is a hard failure.
A silent pass-through is what let a prefix rename invalidate 100+ references with green CI.
"""

import re
from pathlib import Path
from typing import Optional

from .names import (
    declared_agent_ids, discovered_skills, effective_prefix, installed_name,
    resolve_capability,
)

# A leading backslash escapes the slot: `\{{skill: <id>}}` renders as a literal
# `{{skill: <id>}}`, unsubstituted AND unvalidated. capability-lifecycle documents the
# syntax it is itself rendered by, so without this, installing it corrupts its own naming
# reference. `mod` is included in the unescape so the rule is ONE sentence an author can
# hold: "a backslash before any {{...}} slot makes it a literal example."
SKILL_SLOT = re.compile(r"(?<!\\)\{\{skill:\s*([a-z0-9-]+)(?:/([a-z0-9-]+))?\s*\}\}")
AGENT_SLOT = re.compile(r"(?<!\\)\{\{agent:\s*([a-z0-9-]+)(?:/([a-z0-9-]+))?\s*\}\}")
TOOL_SLOT = re.compile(r"(?<!\\)\{\{tool:\s*([a-z0-9]+(?:[-_][a-z0-9]+)*)/([^\s{}/]+)\s*\}\}")
ESCAPED_SLOT = re.compile(r"\\(\{\{(?:skill|agent|tool|mod):[^}]*\}\})")


def resolve_slots(text: str, cap_dir: Path, manifest: dict, rel: str,
                  tool_names=None) -> tuple[str, list[str]]:
    """(rewritten text, errors). `rel` is how the file is named in an error message.

    Order matters: skills, then agents, then the unescape LAST — so an escaped slot was
    never a substitution candidate (the `(?<!\\)` guards saw the backslash) and was never
    validated either. An example naming a placeholder capability is not a dangling
    reference.
    """
    cap_dir = Path(cap_dir).resolve()
    cap_id = cap_dir.name
    own_prefix = effective_prefix(manifest, cap_id)
    errors: list[str] = []
    # Memoized per CALL, keyed by capability id: `resolve()` below is a regex callback, so
    # a file with ten slots naming one foreign capability would otherwise read and parse
    # that capability's manifest ten times. Local, so there is no cache-invalidation
    # question — the dict cannot outlive the one file it was built for.
    seen: dict[str, tuple[Optional[Path], Optional[dict], bool]] = {}

    def foreign(dep_id: str):
        if dep_id not in seen:
            seen[dep_id] = resolve_capability(dep_id, cap_dir)
        return seen[dep_id]

    def resolve(m: "re.Match[str]", kind: str) -> str:
        first, second = m.group(1), m.group(2)
        slot = m.group(0)
        if second is None:                      # own capability
            target_id, target_dir, target_mf = first, cap_dir, manifest
        else:                                   # <cap>/<id>
            target_id = second
            target_dir, target_mf, _ = foreign(first)
            if target_dir is None:
                errors.append(
                    f"{rel}: {slot} names capability '{first}', which resolves in neither "
                    f"personal/ nor upstream/")
                return slot
            if target_mf is None:
                errors.append(f"{rel}: {slot}: capability '{first}' has an unreadable "
                              f"CAPABILITY.md")
                return slot
        target_cap = target_dir.name
        prefix = own_prefix if second is None else effective_prefix(target_mf, target_cap)
        if kind == "skill":
            declared = {i for i, _ in discovered_skills(target_dir)}
        else:
            declared = declared_agent_ids(target_dir)
        if target_id not in declared:
            errors.append(
                f"{rel}: {slot} names no declared {kind} — {target_cap} declares "
                f"{sorted(declared) or 'none'}")
            return slot
        return installed_name(target_cap, prefix, target_id)

    servers = {r["name"] for r in manifest.get("mcps") or []}

    def resolve_tool(m: "re.Match[str]") -> str:
        if m.group(1) not in servers:
            errors.append(f"{rel}: {m.group(0)} names no declared MCP server — "
                          f"{cap_id} declares {sorted(servers) or 'none'}")
            return m.group(0)
        return tool_names.name(m.group(1), m.group(2))

    if tool_names is not None:
        text = TOOL_SLOT.sub(resolve_tool, text)
    text = SKILL_SLOT.sub(lambda m: resolve(m, "skill"), text)
    text = AGENT_SLOT.sub(lambda m: resolve(m, "agent"), text)
    text = ESCAPED_SLOT.sub(r"\1", text)
    return text, errors


def has_tool_slot(root: Path) -> bool:
    """Does any `*.md` under a render carry an unescaped `{{tool:}}` slot?"""
    return any(TOOL_SLOT.search(p.read_text()) for p in sorted(Path(root).rglob("*.md"))
               if p.is_file() and not p.is_symlink())


def resolve_tree(root: Path, cap_dir: Path, manifest: dict, tool_names=None) -> list[str]:
    """Resolve every `*.md` under a render in place. Returns the accumulated errors —
    the caller decides what a dangling slot costs (render: exit 18, after removing the
    half-substituted directory)."""
    errors: list[str] = []
    for path in sorted(Path(root).rglob("*.md")):
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_text()
        out, errs = resolve_slots(text, cap_dir, manifest, str(path.relative_to(root)),
                                 tool_names)
        errors.extend(errs)
        if out != text:
            path.write_text(out)
    return errors


__all__ = ["SKILL_SLOT", "AGENT_SLOT", "TOOL_SLOT", "ESCAPED_SLOT", "has_tool_slot",
           "resolve_slots", "resolve_tree"]
