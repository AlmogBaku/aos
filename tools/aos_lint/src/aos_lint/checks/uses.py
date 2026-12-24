from ..constants import SKILL_SLOT
from ..frontmatter import read_frontmatter
from ..names import declared_agent_ids


# A `{{skill: other/x}}` slot NAMES a foreign skill; it does not put that skill where the
# agent reading the file can load it. An agent's skills are its own folder plus the lines of
# its `skills:` list, so without a `<capability>/<skill>` line the reference resolves to
# nothing at runtime. Only files a non-main agent alone reaches are checked: its
# AGENTS.md, its private skills and the cron prompts it runs. A root skill always reaches
# `main`, which composes through the provider's own link (the routing hint pattern).
def check_uses_reach(ctx) -> None:
    for cap in ctx.caps:
        manifest = read_frontmatter(cap.dir / "CAPABILITY.md").data or {}
        granted: dict[str, set] = {}
        reach: dict[str, str] = {}
        for agent in sorted(declared_agent_ids(cap.dir)):
            scope = f"{cap.rel}/agents/{agent}/"
            refs = (read_frontmatter(cap.dir / "agents" / agent / "AGENTS.md").data or {}
                    ).get("skills")
            granted[agent] = {r for r in refs or [] if isinstance(r, str) and "/" in r}
            for file in ctx.files:
                if file.startswith(scope) and file.endswith(".md"):
                    reach[file] = agent
        for job in manifest.get("cron") or []:
            if (isinstance(job, dict) and isinstance(job.get("prompt_ref"), str)
                    and job.get("agent") in granted):
                reach[f"{cap.rel}/{job['prompt_ref']}"] = job["agent"]

        for file, agent in sorted(reach.items()):
            try:
                text = (ctx.root / file).read_text(encoding="utf-8")
            except OSError:
                continue
            for i, line in enumerate(text.split("\n")):
                for m in SKILL_SLOT.finditer(line):
                    prov, skill = m.group(1), m.group(2)
                    if skill is None or prov == cap.id or f"{prov}/{skill}" in granted[agent]:
                        continue
                    ctx.report("error", "uses/missing", f"{file}:{i + 1}",
                               f'{m.group(0)} is loaded by agent "{agent}", which cannot '
                               f"reach another capability's skill without a grant — add "
                               f"`{prov}/{skill}` to the skills: list of "
                               f"agents/{agent}/AGENTS.md")
