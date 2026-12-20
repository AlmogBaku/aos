from ..constants import (
    AGENT_KEYS_ORDERED, AGENT_REQUIRED_KEYS, AGENT_TOOLS, AGENT_WORKSPACES, MODEL_CLASSES,
)
from ..frontmatter import read_frontmatter
from ..names import declared_agent_ids


def agent_names(cap) -> set[str]:
    """Every agent the capability ships: each `agents/<name>/` holding an `AGENTS.md`."""
    return declared_agent_ids(cap.dir)


# ARCHITECTURE §2.3 — the neutral agent spec carries only what all first-tier
# harnesses can express. Anything else belongs in adapters/<harness>/.
def check_agents(ctx) -> None:
    for cap in ctx.caps:
        agents_dir = cap.dir / "agents"
        if not agents_dir.is_dir():
            continue
        for directory in sorted(p for p in agents_dir.iterdir() if p.is_dir()):
            path = directory / "AGENTS.md"
            file = f"{cap.rel}/agents/{directory.name}/AGENTS.md"
            if not path.is_file():
                ctx.report("error", "agent/parse", f"{cap.rel}/agents/{directory.name}",
                           "an agent is agents/<name>/AGENTS.md")
                continue
            parsed = read_frontmatter(path)
            if parsed.error or parsed.data is None:
                ctx.report("error", "agent/parse", file,
                           parsed.error or "missing frontmatter")
                continue
            data = parsed.data
            for key in data:
                if key not in AGENT_KEYS_ORDERED:
                    ctx.report("error", "agent/unknown-key", file,
                               f'"{key}" is not in the §2.3 neutral vocabulary (no provider '
                               f"names, no harness tuning)")
            for key in AGENT_REQUIRED_KEYS:
                if not data.get(key):
                    ctx.report("error", "agent/required", file, f'"{key}" is required')
            if not parsed.body.strip():
                ctx.report("error", "agent/required", file,
                           "the body is the agent's system prompt and must not be empty")
            if data.get("model_class") and data["model_class"] not in MODEL_CLASSES:
                ctx.report("error", "agent/model-class", file,
                           f"model_class must be one of {{{', '.join(MODEL_CLASSES)}}}")
            for tool in data.get("tools") or []:
                if tool not in AGENT_TOOLS:
                    ctx.report("error", "agent/tool", file,
                               f'tool "{tool}" is not in the neutral vocabulary '
                               f"{{{', '.join(AGENT_TOOLS)}}}")
            if data.get("workspace") and data["workspace"] not in AGENT_WORKSPACES:
                ctx.report("error", "agent/workspace", file,
                           f"workspace must be one of {{{', '.join(AGENT_WORKSPACES)}}}")
