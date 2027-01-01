# AGENTS.md

For any coding agent working in this repo. `CLAUDE.md` is a symlink to this file — edit this
one, never replace the symlink with a copy.

## Read first

1. **`bash tools/check.sh` before every commit.** The one gate; runs exactly what CI runs.
2. **Never commit to `main`** — branch-protected, maintainers included. Branch, then PR.
3. **Sign every commit** (`git commit -s`). Retrofitting DCO rewrites every SHA.
4. **Never push, fork, open a PR or file an issue without the user's explicit approval.**

Full rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## What this repo is

`main` is the built kit and the only source of truth. (`aos` is a placeholder name.) `§x.y`,
ARCHITECTURE and `RFC-00N` in code comments cite the retired design paper: read it with
`git show spec-archive:ARCHITECTURE.md`. It is history, not a rule; write no new citations.

A protocol plus implementations, no runtime: *capabilities* that install into an existing
harness, personalize via an interview, and survive upgrades.

| Capability | Type | Ships |
|---|---|---|
| `kb` | infra | knowledge infrastructure + the `kb` tool |
| `work-tracker` | usecase | commitments, built on kb |
| `capability-lifecycle` | infra | ten lifecycle skills + the `aos-cap` tool |
| `session` | infra | one skill + the `aos-session` tool — open or continue the person's session |

Hermes and Codex are verified by a real install. NanoClaw, OpenClaw, Nanobot, Claude Code
have research-drafted cheat-sheets.

## Commands

`uv` is the only prerequisite — no `package.json`, no `node_modules`. Lint commands elide the
prefix `uv run --quiet --project tools/aos_lint python -m`.

| | Command |
|---|---|
| everything CI runs | `bash tools/check.sh` |
| tier 0 — tool suites | `uv run tests/tool/test_kb.py` · `uv run tests/tool/test_cap.py` · `uv run tests/tool/test_session.py` |
| tier 1 — lint | `aos_lint.cli` · `aos_lint.selftest` |
| tier 1 — gates | `aos_lint.gates.{retired,coverage,kb_commands,privacy}` |
| tier 2 — goldens | `aos_lint.golden.check` |
| **version-bump check** | `aos_lint.cli --base origin/main` |
| the `kb` tool ad hoc | `uv run --project capabilities/kb/tool kb --help` — 23 verbs: `init adopt capture ingest pending inbox find set prune archive search links state grants lint index sync commit history refuse verify config import` |
| live e2e | `tests/golden/PROTOCOL.md`, then `aos_lint.golden.{check --live full-install,normalize}` |

- `aos_lint.cli --base origin/main` is the **only** thing that catches a missing version bump.
- `aos_lint.gates.template_drift` is outside `check.sh`: needs network, skips offline.
- **`uv tool install --force` reuses the cached wheel** — a new module silently does not ship.
  `uv cache clean <pkg>` first. Same reason to prefer `uv run --project` over `uvx --from`.
- **`BaseToolTest` is a concrete leaf (~65 tests), not a base class.** Copy its setUp.
- A capability version bump is up to **four** sites: `CAPABILITY.md`, `MOD.example.md`'s
  `onboarded_version`, and if it ships a tool, `tool/pyproject.toml` + the tool's `VERSION`.

## Layout

| Path | What |
|---|---|
| `capabilities/<id>/` | built capabilities; each has an entry skill named after itself, depth in a sibling `reference/` one level deep |
| `.../reference/harness-<runtime>.md` | per-harness cheat-sheets — schema-checked `mapping` frontmatter + markdown; reference files of the entry skill, so every sheet travels with the render |
| `BOOTSTRAP.md` | the agent-facing install sequence; both entry paths clone first |
| `docs/` | `CONCEPTS` (model) · `INSTALL`/`USAGE` (human) · `TESTING` · `DOGFOOD` |
| `tools/aos_lint/` | the whole repo-side toolchain: `checks/`, `gates/`, test-only `golden/` |
| `tests/` | tier-0 suites, fixtures, golden **data**, transcripts |

`aos_lint` **imports** name computation and manifest vocabulary from the shipped `aos-cap`
rather than mirroring it. `constants.py` owns `KIT_NAME`, so a rename is one file.

**Stay inside your own namespace.** In whatever harness you install into, you own only what you
created: `aos-*` profiles/agents, `aos:<capability>:<cron-id>` cron jobs, and the skill and
agent links `aos-cap skills`/`agents` names. The rest of that harness's root — `~/.hermes`,
`~/.claude`, `~/.openclaw`, the checkout root, per its cheat-sheet — is somebody's live setup.
A KB is written only under `tests/.sandbox/`; a real KB, anyone's at any path, never.
`tests/golden/prestate.sh` proves it for Hermes; a second harness needs its own.

## Rules that are easy to break

- **The overlay family** (`MOD.md`) is user-owned. Upstream never ships, writes or merges
  those paths; do not create them here. `.aos/` is machine-local, gitignored — `kb-registry.yaml`
  and `harness.yml` live there, not in `personal/`.
- **Rule of two** — a manifest field exists only once two in-repo capabilities need it
  machine-read. CONTRIBUTING lists what was left out on purpose; don't helpfully add it.
- **Extra fields: the word is `metadata`.** In an *external* schema (`SKILL.md`) our extensions
  nest under its hatch — `metadata.aos.*`. In *our own* (`CAPABILITY.md`, `.kb/base.yml`), `x-*`
  is reserved for third parties; what *we* need becomes a real field or stays prose.
- **No program anywhere** — `install`/`update`/`import` are conversational actions. Per-harness
  support is a cheat-sheet, never adapter code, and an aid rather than a gate.
- **Names are computed and single-owner.** A skill installs as `<skill_prefix><id>`
  (`aos-cap skills`); an agent the same way (`aos-cap agents`, own namespace, same exit 17, no
  `agent_prefix` — rule of two). Skills are verbs, agents are roles. Never rename at install to
  dodge a collision; fix the package.
- **References are slots, never computed names.** Write `{{skill: <id>}}` / `{{agent: <id>}}`
  and the render substitutes. A hardcoded name rots on a prefix change; a bare id names nothing.
  A dangling slot fails the render (exit 18) and CI. A leading backslash escapes an example —
  which is what lets the docs teaching this rule survive being rendered by it.
- **Skill scoping** — `skills/<id>/` goes to the agent the capability is given to (`main`
  unless the install names another); `agents/<agent>/skills/<id>/` to that agent only.
  Another capability's skill reaches your agent only through a `<capability>/<skill-id>`
  line in its `AGENTS.md` `skills:`; otherwise compose through `main` or a tool on PATH.
- **Entry-skill anatomy** — `skills/<id>/SKILL.md`, depth one level deep, no chains.
  `CAPABILITY.md` is the installer's briefing (never loaded at runtime); the entry skill is the
  runtime face.
- **KB safety** — `audience: shared` KBs never accept LLM-routed writes. Capture latency is
  sacred: routing is never a synchronous prompt.
- **Single-owner cron jobs** — each `cron[]` entry runs in exactly one harness at a time.

## Changing a decision

Open an issue with a counter-proposal, then change the rule and the code in one PR. Never reword
a rule quietly, and never settle an open question inside a skill.

## Building a capability

- **A capability is:** `CAPABILITY.md` (typed frontmatter + installer's briefing), the
  `skills/<id>/` entry skill plus focused skills, `agents/<name>/AGENTS.md` if it needs one,
  `ONBOARDING.md` + `MOD.example.md` **as a pair or neither**, plus `kb/` and `adapters/` as needed.
- **This repo is public.** Capabilities are extracted from a live private setup, but nothing
  personal lands in a committed file: no real names, companies or relationships; no secrets; no
  actual KB content. `ONBOARDING.md` ships *questions*, `MOD.example.md` *placeholders*. Lift
  the mechanism, genericize the content; when in doubt, redact.
- **A gap in a contract means fixing the contract, not diverging.** A capability
  silently inconsistent with a contract is a bug in one or the other — never something to leave
  standing.
- **"Does it work"** = can the harness LLM, given only the capability + cheat-sheet + a fixture
  `MOD.example.md`, produce a correct install? That is the golden-render test — dogfood it on
  Hermes for real.

## Adding documents

- Match the section skeleton of the family you're adding to.
- Relative cross-links; inline mermaid. **Every mermaid block must parse** — a `;` inside a
  *sequence-diagram* message is a statement separator and breaks rendering (use `—`). Fine
  inside a quoted flowchart label.
- Adding or removing a capability means updating the tables that index it: here and the README.
- A contract no capability exercises gets cut. Sharpen an existing section
  rather than adding one.
