---
name: capability-lifecycle
description: The aos capability lifecycle's front door. Use when the user asks to
  install, update, upgrade, remove, or customize an aos capability, mentions or shares
  a CAPABILITY.md or a capability directory, asks what capabilities are installed
  or what aos is, or asks about the manifest, the lockfile, or a harness cheat-sheet.
  Routes to the narrower skill that owns the job — capability-install, capability-upgrade,
  capability-remove, capability-onboard, capability-evolve, capability-import, capability-build,
  capability-contribute, capability-review — and carries the household layout, the
  install contract and the naming rules they all share. Do NOT use when one of those
  already matches the ask; this is the map, not the work.
metadata:
  aos:
    origin: capability-lifecycle@0.15.1
---
# capability-lifecycle — the map

Capabilities are self-describing prompts; **you are the installer**. Judgment is yours;
bookkeeping is `aos-cap`'s (`aos-cap --help` — the lockfile is its file, never edit
the YAML). Everything lives in the household `<KIT>/tests/.sandbox/aos-home` — the aos home:
`--home`/`AOS_HOME`, else `~/aos` (not your home directory): `upstream/` the pristine
kit clone, `personal/` the user's private repo (their MOD files and their private
capabilities — source only), `rendered/` every installed capability's render, the
unversioned build output harnesses symlink to (written only to `rendered/.staging/<id>/`,
put live only by `aos-cap swap`), `.aos/` machine
state (the lockfile; `harness.yml`, the household's harness — `aos-cap harness show`).
The diff gate is never optional. `MOD.md` states the user's personalization — what they
changed from the shipped defaults, current state, edited in place: you re-apply it, you
never overwrite it — and you never write anything to upstream (PR, issue, +1, push, fork,
remote branch) without the user's explicit approval. The full rules:
`reference/contract.md`. The overlay doctrine (interviews, transform, capture,
promote/retire, persist): `reference/overlay.md`. Naming, installed skill names, and the
uniqueness gate: `reference/naming.md` — read it before authoring or installing anything
that ships a skill. Names are **computed, never authored**: write `{{skill: <id>}}` and
`{{agent: <id>}}` in prose and `aos-cap render` substitutes the installed name. A
backslash-escaped slot stays literal, which is how this sentence survives its own render.

| Ask | Where it goes |
|---|---|
| "install <capability>" · a capability offered for install | capability-install |
| "update" / "upgrade" (kit-wide or one capability) | capability-upgrade |
| "remove/uninstall <capability>" | capability-remove |
| "run/redo my interview" · bootstrap a new user | capability-onboard |
| "wrap what I already built into a capability" | capability-import |
| something recurring/systemic to build | capability-build |
| "fix/change <capability> for everyone" · contribute upstream | capability-contribute |
| "change how <capability> behaves for me" | capability-evolve |
| "promote my tweak" / "this should be for everyone" | capability-evolve classifies, then hands to capability-contribute |
| "review/audit <capability>" · before contributing · "something looks wrong here" | capability-review — read-only, architecture first |
| "what's installed?" | `aos-cap list` |
| install, or name in `depends`, a capability from another repo (`owner/repo/capability`) | `reference/outside.md` |
| your harness's mapping | `reference/harness-<harness-runtime>.md` — frontmatter `mapping` (one row per aos concept and `depends.host` word) plus the harness's judgment; an aid, not a gate: loaded per operation, never standing context; none → `reference/no-cheatsheet.md` |

Manifest quick facts: CAPABILITY.md frontmatter is strict-typed (`aos-cap manifest <dir>` parses and validates it — its
errors name the field and rule); the fields are `id · version · tags · summary · depends · cron · skill_prefix · kb · mcps`
(a `cron` entry: `id · expr · agent · prompt_ref · exec · degraded`), `x-*` reserved for
extensions; the prose below the frontmatter is the installer's briefing, never runtime context. Skills are found by
presence: `skills/<id>/SKILL.md` goes to the agent the capability is given to (`main` unless the install names
another), `agents/<agent>/skills/<id>/SKILL.md` to that agent only. A skill's id is capability-local — the name it installs
under is `aos-cap skills <dir>`'s answer, and it is single-owner across the whole harness;
an agent's works the same way, from the same prefix, via `aos-cap agents <dir>`
(`reference/naming.md`).

## Experience

Every lifecycle interaction is **warm + expert: concept before mechanics,
explain-then-act**. Before doing anything visible, say what is about to happen and what
it buys the user — then proceed; the diff gate is the safety net, not repeated consent
prompts. Batch questions; if you can infer it, don't ask. Set expectations before slow
steps ("installing the tool takes a minute"). Show the gate as a payoff: each artifact →
what it does for you. Close with a specific, celebratory summary — what was installed,
where, which cron jobs, any degraded modes — never a vague "done." User-facing lines are
warm prose; your internal steps stay silent.
