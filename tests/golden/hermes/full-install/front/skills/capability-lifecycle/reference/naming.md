# Naming and skill identity

Binds anyone authoring or installing a capability. The lint code after each rule is what
enforces it in the kit's CI (`aos_lint.cli`, the kit's Python linter); this file is the same rules at
runtime, where CI cannot reach. If the two ever disagree, the code is the bug.

## Contents

- What to name things
- Installed names — the identity that ships
- Uniqueness is a gate, not a convention
- Agent Skills conformance
- Where `skill-creator` fits

## What to name things

- **Skills are action-oriented**: `install`, `evolve`, `capture`, `route`. A skill is a job
  the agent does.
- **Agents are role-oriented**: `archiver`, `steward`, `librarian`. An agent is someone who
  holds a job.
- **The entry skill is the exception**: it is named after its capability (`kb`,
  `work-tracker`), because it is the capability's front door, not one of its jobs.
  (`structure/entry-skill`)
- Never a vague name (`helper`, `utils`, `tools`) and never a bare noun (`documents`,
  `data`). Pick one pattern per capability and hold it.

## Installed names — the identity that ships

A skill id is **capability-local**. The name a harness sees is computed:

```
prefix         = skill_prefix from CAPABILITY.md, if declared and non-empty
                 else "<capability-id>-"
installed name = the id, if it is the capability id           (the entry skill)
                 the id, if it already starts with the prefix (never doubled)
                 prefix + id, otherwise
```

`aos-cap skills <cap-dir>` prints the mapping; it is the only sanctioned way to compute
it. Write bare ids — an id that already carries its prefix is an error, not a shortcut
(`skills/prefix-redundant`), and a malformed `skill_prefix` is too (`skills/prefix-format`).

Consequences that bite if you forget them:

- **The render directory and the symlink both use the installed name**, and so does the
  render's frontmatter `name`. One identity, every harness — no per-harness rewriting.
  `aos-cap render` does this; do not hand-copy a skill.
- **Cross-skill references in prose are authored as slots, never as names.** A reference
  resolves by name at runtime, and that name is computed — so write a slot and let the render
  compute it: `{{skill: route}}` for a sibling skill, `{{skill: kb/route}}` for another
  capability's, `{{agent: archiver}}` for an agent. `aos-cap render` substitutes the
  computed installed name in every `*.md` it renders, so the shipped prose names the skill
  exactly as the harness knows it and the source cannot go stale. Neither a bare id nor a hardcoded installed name is a reference:
  the first names nothing once installed (`skills/ref-unqualified`), the second silently
  rots the moment a `skill_prefix` changes (`skills/ref-hardcoded`). A slot naming no
  declared skill or agent is a dangling reference — the render fails at exit 18 and CI at
  `skills/ref-dangling` (`agents/ref-dangling` for an agent slot). A leading backslash makes a slot a literal example, unsubstituted
  and unvalidated, which is how the examples in this rule survive being rendered.
- **A slot names another capability's skill; only a `skills:` line puts it where your agent
  can load it.** A non-main agent's skills location holds only what is linked into it, so a
  `{{skill: kb/route}}` it reads — in its skills or in a cron prompt it runs — needs
  `kb/route` in that agent's `AGENTS.md` `skills:` (`uses/missing`). A file `main` loads
  too stays silent: main composes through the provider's own root-skill link.
- The `metadata.aos.origin` stamp is added by `aos-cap render` at install and never shipped
  upstream. (`skill/origin-tag`)

### Agents are computed the same way

An agent id is capability-local too, and harnesses keep agents in a flat per-harness
namespace exactly like skills — `~/.hermes/profiles/<name>/`, `~/.claude/agents/<name>.md`.
So the identity that ships is `<skill_prefix><agent-id>`, by the same three lines above, and
`aos-cap agents <cap-dir>` prints the mapping. It is the only sanctioned way to compute an
agent's installed name. An `archiver` agent in a capability whose `skill_prefix` is `kb-`
installs under that prefix, exactly as a skill would — and in prose you name it
`{{agent: archiver}}`, never the computed result. The single-owner rule is the same rule, and so is
**never rename at install time** — the name belongs to the package.

**Why agents reuse `skill_prefix` and there is no `agent_prefix`.** §2.2's rule of two: a
manifest field exists only once **two** in-repo capabilities need it machine-read. Today
neither `kb` nor `work-tracker` wants its agents under a different prefix than its skills —
one prefix per capability is what both namespaces want — so a second field would be a
schema addition with one hypothetical user. What would justify one: two capabilities that
genuinely need divergent prefixes (say a harness that caps agent names shorter than skill
names, forcing an abbreviation on one side only). Until then the reused field is the
answer, and adding `agent_prefix` reflexively skips the conversation it should have had.

## Uniqueness is a gate, not a convention

Harnesses keep **one flat skill namespace**, and a second flat one for agents. Two skills —
or two agents — with one name is a silent override, so both names are single-owner: the same
rule cron jobs have (§5.5).

- In the kit, two capabilities computing the same installed name is an error.
  (`skills/installed-collision`)
- At install, `aos-cap --home <KIT>/tests/.sandbox/aos-home skills <cap-dir> --check --harness-skills <dir>…` is
  the gate. If a harness installs skills as flat `<name>.md` files, pass the same directory —
  the gate reads both forms. It
  checks three places: every capability in the household, the skill links the lockfile
  records for other capabilities, and the skills the harness already has — including ones
  aos never installed. Exit 17 means a collision; the report names the owner.
- **Never resolve a collision by renaming at install time.** The name is part of the
  package: fix it upstream (capability-contribute), or in the user's own capability
  (capability-evolve → the source, not the overlay). Renaming locally would make the
  user's harness disagree with everyone else's.
- Links this capability already owns are exempt, so re-installing and upgrading are clean.
- **Read the `checked:` lines it prints.** A clean result names every source it consulted,
  and says so in capitals when one could not be reached (no household resolved, no
  `--harness-skills` given). "Clean" against two of three sources is not clean — pass
  `--home` and the harness's skills dirs.
- **Agents get their own gate, same exit code**: `aos-cap --home <KIT>/tests/.sandbox/aos-home agents <cap-dir>
  --check` — run it alongside the skills gate for any capability that ships `agents/`. It
  checks **two** of the three sources: the household's other capabilities and the lockfile's
  recorded links. The third — the agents *already in the harness* — is deferred, because
  enumerating them is a different command per harness (`hermes profile list`,
  `ls ~/.claude/agents/`, `openclaw agents list`, `ncl groups list`, `ls agents/`) and no
  shipped capability collides there yet. The report says
  `NO --harness-agents SUPPORTED YET` in as many words, so glance at what the harness
  already has before you create an agent. A capability with no `agents/` directory is clean
  and exits 0 — that is the common case, not an error.

## Agent Skills conformance

Every `skills/<id>/` folder must stand alone as a valid Agent Skills folder:

- `name` ≤64 chars of `[a-z0-9-]`, equal to the directory name, and free of the reserved
  words `anthropic` and `claude`. The limits apply to the **installed** name, since that is
  what ships. (`skill/name`, `skill/name-dir`, `skill/reserved-word`, `skills/installed-name`)
- `description` non-empty, ≤1024 chars, third person, and it says both what the skill does
  **and when to use it** — it is the only thing loaded until the skill triggers.
  (`skill/description`, `skill/description-when`)
- **No angle-bracket tags in `name` or `description`.** Both are injected into the system
  prompt, where `<capability>` reads as markup; put placeholders in the body.
  (`skill/xml-tags`)
- Frontmatter carries spec fields only — `name`, `description`, `license`, `allowed-tools`,
  `metadata`, `compatibility`. Harness-specific keys go under `metadata`.
  (`skill/unknown-key`)
- SKILL.md body under 500 lines; depth goes in a sibling `reference/`, **one level deep**.
  A reference file may not link to another reference file — a file reached through a file
  gets read only in part. (`skill/body-length`, `skill/nested-reference`,
  `skill/no-cross-path`)
- A reference file over 100 lines opens with a `## Contents` block, so a partial read still
  shows its scope. (`skill/reference-toc`)
- Scripts are executed, never loaded as context. Say which you mean: "run
  `analyze.py`" vs "see `analyze.py` for the algorithm". Forward slashes in every path.
- A skill is found by presence: `skills/<id>/` goes to `main`, `agents/<agent>/skills/<id>/`
  to that agent only — an agent never loads a skill it was not given. Another capability's
  skill reaches your agent only through a `<capability>/<skill-id>` line in its `skills:`.
  (`uses/missing`)

## Where knowledge goes — only the skill folder travels

An installed skill is a folder in a flat set of skills. There is no capability beside it,
no package root, no sibling `harnesses` or `tool` directory. So **a shipped skill may only
reference paths inside its own folder** — `reference/`, `scripts/`, `templates/`. Anything
else sends the agent hunting for a path that exists in the source tree and nowhere on the
machine it is running on.

Three ways to reference something, and they cover every case:

| What you need | How to write it |
|---|---|
| depth for this skill | a plain relative path from SKILL.md — `reference/<topic>.md`, `scripts/check.py` |
| another skill, or knowledge it owns | name the skill (`capability-lifecycle`), then its own path — the agent loads the skill, and the path resolves inside it (`skill/no-cross-path`) |
| something in the household | write it from a root — `<aos_home>/upstream/capabilities/<id>/…`, `<aos_home>/personal/…` — which does resolve at runtime |

Consequences worth stating, because each one was a real bug:

- **Package-level knowledge belongs in a `reference/` file of the skill that reads it**, not
  in a capability-level directory. That is why the per-harness cheat-sheets are
  `reference/harness-<runtime>.md` here, and not a file in a capability-level `harnesses`
  directory: that shape resolved for the installer reading the clone, and for nobody else.
  (`skill/package-path`)
- **A `reference/` file may not link a sibling `reference/` file.** A file reached through a
  file gets previewed (`head -100`), not read — so the chain silently truncates.
  (`skill/nested-reference`)
- **Never a parent-directory reference.** The materialized directory carries the installed
  name, not the source id, so climbing out of the skill folder breaks even when the path
  looks right in the repo. (`skill/no-cross-path`)
- When you write a path for the *user's* tree — a KB's `.kb/pending/`, a draft's
  `agents/<name>/AGENTS.md` — say once which root it is relative to. Those are data
  locations, not load targets, and an unrooted one is a guess.

## Where `skill-creator` fits

Anthropic's `skill-creator` skill is installed alongside this capability (see its
CAPABILITY.md) and owns **generic skill craft**: drafting a skill, tuning a description for
triggering, running evals, packaging. Use it when writing or improving a skill's content.

It knows nothing about aos, so this file owns everything above: installed names and the
prefix, the uniqueness gate, action-vs-role naming, the entry-skill rule, skill
scoping, `{{mod}}` slots, and the overlay family. **Where the two disagree about a name,
this file wins** — aos installed names are computed, not chosen. If `skill-creator` is
absent (no network, no plugin mechanism), nothing here changes; it is an aid, not a gate.
