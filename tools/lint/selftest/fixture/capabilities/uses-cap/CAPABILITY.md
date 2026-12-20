---
id: uses-cap
version: 0.1.0
tags: [usecase]
summary: Plants a foreign skill reached by its own agent without a skills line.
depends:
  capabilities: [name-cap, prefix-cap]
cron:
  - id: nightly
    expr: "0 3 * * *"
    agent: scribe
    prompt_ref: schedules/nightly.md
    degraded: skip
---

Plants uses/missing three times (the scribe's body, a skill only the scribe loads, a cron prompt
it runs) and a dangling slot in that prompt. Two references must stay silent: one in a root
skill main also loads, one the scribe's `skills:` line covers.
