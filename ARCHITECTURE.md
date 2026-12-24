---
title: "aos — Architecture v0.1"
status: draft-for-group-review
date: 2026-07-17
license: MIT
---

# aos — Architecture v0.1

> **`aos` is a placeholder name** (RFC-001 picks the real one). Everything else in this document is a **firm position with rationale** unless it explicitly points at an RFC. Firm ≠ final: attack any position by opening an issue against the specific section — but bring a counter-proposal, not a preference.
>
> How to read it: §1 is the story and the mental model; §3 is the one inviolable contract; §8 indexes every decision — firm positions here, open questions in [rfcs/](rfcs/). The concrete deep-dives (a capability dissected file-by-file, the install flow step-by-step, the KB/authorization layer) live in [design/](design/).

**License: MIT.** Decided, not an RFC.

---

## 1. Overview

### 1.1 What this is

**Harnesses are batteries-not-included. This kit is the batteries.**

And the batteries are a commons. Harness vendors and startups are commercializing exactly this layer — the chief-of-staff, the second brain, the building blocks. Everyone here builds it anyway, for themselves; nobody should pay rent on it, and a personal chief of staff should not be anyone's proprietary IP — it's something everybody will have. That is the reason this project is open source (MIT), and it is a design input, not a preamble: the kit optimizes for *builders owning their own setup*, never for a hosted product's convenience.

A shared, open-source layer of **capabilities** — packaged personal-ops use cases (knowledge base, commitment tracking, daily briefing, news tracking, voice interaction…) that install into the agent harness you already run (Hermes, NanoClaw, OpenClaw, Nanobot, Claude Code first; OpenCode next), personalize themselves to you through an onboarding interview, and keep your personalization intact across upstream updates.

**And it is not that complicated. The kit is two things: a protocol — the backbone — and a set of implementations.** (Kickoff consensus — the counterintuitive argument that won the room: keep it simple and stupid; the new software is a prompt.) The **protocol** is the agreement on how you ship a capability, change it, and keep it updated — the contracts in this document. The **implementations** are the capabilities themselves: markdown files, scripts, the thin infra layer (which is, at bottom, prompts). There is no runtime, no framework, no machinery to maintain.

What does a protocol even look like in the prompt era? **`SOUL.md` is the existence proof.** A file with an agreed name and agreed semantics that any agent, on any harness, knows how to read — that *is* a protocol now, the way a wire format used to be. The harness world already runs on this species (`SOUL.md`, `AGENTS.md`, `HEARTBEAT.md`); this kit's backbone is simply more members of it: `CAPABILITY.md`, `MOD.md`, the cheat-sheet (`capabilities/capability-lifecycle/skills/capability-lifecycle/reference/harness-<harness-runtime>.md`, §5.2), `kb-registry.yaml`, the `## Grants` table, the `log.md` line.

That is also why this unlocks more than we could build before: once the backbone lands, *everybody just contributes implementations* — the system evolves by contribution, not by anyone building a platform. Every section of this document should be read against that bar: anything that smells like a system rather than a protocol is a bug.

Two consequences of "batteries", stated as firm positions:

- **Capabilities ship with the kit and are designed to play along with each other.** This is a curated, composing set — work-tracker writes through the kb router and reads the global MOD.md working-hours model, interviewing runs on ptt-mode — not an arbitrary pile of independent packages. Composition is a merge criterion, not an accident.
- **One git repo.** Everything kit-related lives in the shared repo; you enable/disable per user. Contributing a capability means contributing it *to the repo*. A clarification the household layout (§3.1) makes necessary: **locally registered source roots are in scope** — the user's own `personal/` root holds their private capabilities, and future sibling roots ("distributions", e.g. an org's shared capability repo) are the named seam for that growth. A capability the user names by its repo (`owner/repo/capability`) is **in scope since 2026-12-24** (§2.2, §9). What remains **explicitly out of scope for v1 is external capability *distribution*** — registries, marketplaces, out-of-repo discovery; maybe someday, not now, and no contract in this document is designed around that future.

The one-story version — **the personal trainer**:

> A collaborator built a personal-trainer capability inside *their* Hermes: a skill, a cron that checks in every morning, a chunk of persona prompt. They run `aos import`, which wraps it into a capability package and splits out their personal nuances into their overlay. They open a PR; it lands in the shared repo. You install it: `aos install personal-trainer`. Onboarding interviews *you* — your goals, your gym days, your injuries — and writes *your* overlay. The harness agent takes the original capability, adapts it to your overlay, and wires it into *your* harness. Six weeks later the author ships v0.2; `aos update` re-renders your install from the new version plus your MOD.md — nuances intact by construction. Neither of you rewrote anything.

Every contract in this document exists to make that loop work: **wrap → share → install → personalize → upgrade**.

> **A note on `aos <verb>`.** `aos import`, `aos install`, `aos update` and friends are **conversational actions, not a CLI program**. You ask your harness agent in plain language — *"import my trainer use-case into the kit"*, *"install personal-trainer"*, *"update my capabilities"* — and it carries the request out by following the relevant capability's skill (§5.1: the harness's own LLM is the installer). `aos <verb>` is just readable shorthand in this document (and, on harnesses with slash-commands, an optional alias); **no external program does the work.** The only thing any helper tool ever touches is deterministic bookkeeping — hashes, the lockfile, diffs (RFC-004); every judgment is the agent's.

```mermaid
flowchart LR
    A["Author's harness<br/>(a use case they already built)"] -->|"aos import<br/><b>wrap</b>"| B["Capability package"]
    B -->|"PR<br/><b>share</b>"| C["Shared repo"]
    C -->|"git pull · aos install<br/><b>install</b>"| D["Onboarding interview<br/>→ your MOD.md"]
    D -->|"LLM transform<br/><b>personalize</b>"| E["Your version,<br/>in your harness"]
    C -->|"author ships next version"| F["aos update · re-render<br/>fresh upstream × MOD.md<br/><b>upgrade</b>"]
    F --> E
```

### 1.2 Mental model: atomic design

The layering borrows from Brad Frost's atomic design, as an analogy (the spec's own terms stay concrete):

| Atomic design | Here | Example |
|---|---|---|
| Atoms | **Skills** (Agent Skills spec folders) | `capture`, `route-to-kb`, `tts-speak` |
| Molecules | **Infrastructure capabilities** (`tags: [infra]`) | knowledge base, capability-lifecycle, ptt-mode |
| Organisms | **Use-case capabilities** (`tags: [usecase]`) | GTD capture, time blocking, personal trainer |
| Templates | **The capability as shipped** — generic structure, personalization slots empty | `capabilities/work-tracker/` upstream |
| Pages | **The personalized install** — the template instantiated with *your* overlay in *your* harness | the GTD capture actually running in your Hermes |

<p align="center">
  <img src="diagram.svg" alt="aos architecture: skills (atoms) compose into infrastructure capabilities (molecules) and use-case capabilities (organisms); MOD.md (templates) feeds an agentic transform that per-harness cheat-sheets turn into personalized installs (pages) on Hermes, NanoClaw, OpenClaw, Nanobot, and Claude Code" width="860">
</p>

*The whole picture: **atoms** (skills) compose into **molecules** (infra capabilities) and **organisms** (use-case capabilities); your **MOD.md** overlay feeds the agentic transform, which per-harness cheat-sheets turn into the **pages** running in your harness.*

Two consequences worth making explicit:

- **Layering is metadata, not architecture.** There is one package format and a `tags` field — no separate species for "horizontal" vs "vertical" vs "harness-modifying" capabilities. A capability that ships harness-native code (a permission gate, a Hermes hook) is an ordinary capability whose harness adapter carries a `plugins/` directory (§2.4).
- **The shipped capability and the installed capability are different artifacts.** Upstream ships templates; your harness runs pages. The transform between them (§3) — not the package format — is where personalization lives, and it is the framework's load-bearing contract.

### 1.3 The seven problems — the acceptance criteria

Everything here exists to solve seven problems. If a design only hits four, it hasn't solved the problem; Appendix A maps each to its mechanism:

- **A. Share the horizontals** — build the KB / voice / scheduling / overlay layer *once* instead of everyone reinventing it.
- **B. Share the verticals** — ship "time blocking" or "meeting recap" in a form someone else can install without rewriting.
- **C. Cross-harness portability** — write a use case once; install it into Hermes, NanoClaw, OpenClaw, Nanobot, Claude Code, OpenCode.
- **D. Preserve personalization** — each user keeps their own nuances, hours, voice, red lines — without forking.
- **E. Enable upgrades** — `git pull` brings improvements without stomping the personalization.
- **F. Cover harness modifications** — some things (permission gates, hooks) require modifying the harness itself; they must fit the same model.
- **G. Lower the contribution barrier** — everyone already has a working version; "wrap what you already built" must feel easy, not like a rewrite.

Two ecosystem facts (researched, mid-2026) constrain everything:

1. **The Agent Skills spec (SKILL.md folders, agentskills.io) is the only primitive that is portable today** (~40 harnesses). Everything portable in a capability is expressed as spec-compliant skill folders; everything else is per-harness.
2. **Nothing else rhymes.** Hooks, schedules, sub-agent definitions, and memory files differ materially across harnesses (declarative JSON vs TS modules vs YAML recipes vs workspace markdown). Cross-harness support is therefore a **translation** concern — per-harness cheat-sheets the installing LLM reads (§5) — and a capability honestly declares what it needs from a host rather than pretending the seam doesn't exist.

---

## 2. The capability package

**The right mental model is a distro package (apt/dpkg).** Installing one package does many things — drops files in `etc/`, creates launchers, registers services, sometimes installs a kernel module. Installing one *capability* does many things — places skills, creates a sub-agent/persona, registers schedules, injects context, sometimes drops a harness plugin. And like a package, a capability **declares** all of it; the installer (here: the harness LLM, §5) performs it, records it, and can reverse it.

### 2.1 Directory layout

```
capabilities/<id>/
  CAPABILITY.md              # manifest: typed frontmatter + prose install briefing — §2.2
  README.md                  # for humans & PR review: what it does, support matrix
  skills/<id>/               # the ENTRY SKILL (same name as the capability) — §2.5
    SKILL.md                 #   the capability's runtime face: a short map
    reference/               #   on-demand depth, one level from SKILL.md
    scripts/                 #   bundled executables (run, never loaded) — §2.4
  skills/<skill-id>/         # further Agent Skills folders — the portable core. Root skills
    SKILL.md                 #   go to the agent the capability is given to (`main` unless
    templates/ | scripts/    #   the install names another) — §2.2. Skills bundle their own
                             #   assets (Agent Skills pattern)
  agents/<agent>/            # an agent the package ships — §2.3 (only if it needs its own agent)
    AGENTS.md                #   frontmatter = wiring, body = system prompt
    <job>.md                 #   its cron prompt bodies, beside it
    skills/<skill-id>/       #   its private skills: this agent only
      SKILL.md
  ONBOARDING.md              # frontmatter = typed questions (id, prompt, type, required,
                             #   secret, re_ask) — ALSO validates MOD.md frontmatter (§3.1);
                             #   body = the conversational interview script. Same file-shape as
                             #   CAPABILITY.md. Optional; found by convention (no manifest pointer)
  MOD.example.md             # shipped seed for the user's MOD.md (§3.1); upstream owns it.
                             #   the user's own MOD.md is created at install in the MIRRORED
                             #   path under personal/ — never inside this tree (§3.1)
  docs/                      # optional: design and reference prose for CONTRIBUTORS, not a
                             #   runtime load target. A capability whose own architecture is
                             #   worth drawing draws it here (design.md), and a long
                             #   command/field reference lives here rather than bloating a
                             #   skill that must stay a map
  kb/                        # only if it touches KBs: zone templates, schema fragments
  tool/                      # only if it ships an installable deterministic tool (§2.4):
                             #   a uv package (pyproject + src/) whose install step the briefing names
  adapters/<harness>/        # only harness-specific overrides & native code (incl. plugins/)
```

**Normative:** every `skills/<id>/` and `agents/<agent>/skills/<id>/` folder MUST be a valid Agent Skills folder on its own — a harness with nothing but skill support can still consume the atoms. Everything outside `skills/` and `adapters/` MUST be harness-neutral (the capability-lifecycle capability's per-harness cheat-sheets are the sanctioned exception — *knowledge* with schema-checked frontmatter (§5.2), never code; they live as `reference/harness-<runtime>.md` files of the entry skill that reads them, so they travel with the render and resolve from an installed skill). If a capability's `adapters/` content outweighs its neutral core, the linter flags it: that is a sign the "neutral" design is fictional and the capability should say so honestly in its support matrix.

**Skill packaging (normative, per the Agent Skills best-practices):** a SKILL.md body stays under 500 lines; anything deeper moves to files the skill references **one level deep** (no reference chains); deterministic assets — templates, scripts — ship *inside* the skill directory (scripts are **executed, never loaded into context**); descriptions are third-person and carry concrete triggers (activities, literal user phrases, proper nouns). Skills state their one load-bearing invariant up front, and mark each section's authority explicitly: may auto-fix, report-only, or ask-first. **A skill's id is capability-local; the name it *installs* under is the shipped identity** — computed, never authored: `<skill_prefix><id>`, where `skill_prefix` is the capability's declared prefix (§2.2) or its id, and the entry skill installs verbatim. Harnesses keep **one flat skill namespace**, so that installed name must be **self-descriptive out of context and globally unique**: a generic verb (`install`, `update`) says nothing next to thirty other skills, and two capabilities claiming one name is a silent override. Ids name actions (`install`, `drain`); agents (§2.3) name roles (`archiver`). Enforced deterministically at both ends — kit-side lint on the computed name, and an install-time gate (§5.4) against the household, the lockfile, and the skills the harness already has. A collision is resolved in the package, **never by renaming at install time**. And **in-capability cross-skill references are authored as slots, never as a name or a relative path.** A reference resolves by name at runtime, and that name is computed — so shipped prose writes `{{skill: <id>}}` (or `{{skill: <cap>/<id>}}` for another capability's, `{{agent: <id>}}` for an agent) and the render substitutes the computed installed name. Neither of the two obvious alternatives is a reference: a bare id names nothing once installed, and a hardcoded installed name rots silently the moment a `skill_prefix` changes — a whole family of references left pointing at nothing, with no error anywhere. A slot naming no declared skill or agent fails the render deterministically and fails kit-side lint. A **leading backslash** escapes a slot as a literal example (`\{{skill: <id>}}`), which is what lets the documents that teach this rule survive being rendered by it. Relative paths stay inside the skill's own folder, which the whole-folder render keeps intact; a reference into a *sibling* reference file gets read only in part.

### 2.2 The manifest: `CAPABILITY.md` — markdown + frontmatter, minimal by rule-of-two

**Firm position on format:** the manifest is a markdown file with typed YAML frontmatter — the same pattern as SKILL.md and MOD.md, so the whole kit speaks one format. **Frontmatter** carries the machine-checkable declarations below (CI-validated); the **body** is the prose install narrative the installing LLM reads ("installing this creates a steward agent that…", ordering notes, judgment guidance the frontmatter can't express). `README.md` stays separate for humans: what it does, the support matrix. Pure-data files with no narrative (kb-registry.yaml, lockfile) stay YAML.

**Firm position on content:** the frontmatter contains **only fields with a day-one machine consumer** (the installer, the KB router, the linter). Anything speculative stays prose until **two in-repo capabilities need it machine-read** (the *rule of two*); then, and only then, it graduates to schema. Fields nothing consumes are deleted on sight — a dead manifest field is a lie contributors will cargo-cult. The `x-*` prefix is reserved as the extension namespace **for other parties**: predefined fields are strict, `x-*` is free, nothing else is tolerated — the lint allowance lands when someone actually needs it. The direction matters, and it is the half this position originally left implicit: `x-*` reserves **our** manifest for fields *someone else* needs, so reaching for it ourselves would let a field skip the rule-of-two conversation it is supposed to have. The kit's own extensions to an **external** schema go in that schema's own hatch instead — `SKILL.md` is the Agent Skills spec's, so the install-time provenance stamp is `metadata.aos.origin`.

> **Amendment (2026-07-29).** This position previously cited *"the `x-aos-origin` precedent"*, which no longer exists in that form: that key was a top-level `x-` field **in `SKILL.md`** — us inventing namespace in a schema we are a vendor in, which is the opposite of what the rule should have said. Moving it to `metadata.aos.origin` removed the precedent and forced the rule to state its own direction. The position itself is unchanged for `CAPABILITY.md`, which is ours.

```yaml
# CAPABILITY.md frontmatter
id: work-tracker
version: 0.1.0                 # semver; overlays record which version onboarded them
tags: [usecase]                # infra | usecase — metadata, not architecture (§1.2)
summary: Commitments the user must keep themselves — captured as they speak, scheduled
         immediately, maintained nightly, completed with an exit.

depends:
  capabilities: [kb, capability-lifecycle]   # no version ranges, on purpose: an id resolves to the installed capability (§3.1) —
                                   # every capability in your clone is from the same commit
  host:                        # enumerated vocabulary — §5.2; per key: required | preferred | optional
    cron: preferred            # preferred ⇒ install proceeds degraded if absent (§5.5)
    calendar.write: preferred

cron:
  - id: nightly-steward
    expr: "0 23 * * *"         # neutral cron expression; installing LLM translates per cheat-sheet
    agent: steward             # judgment work: an agent wakes with a prompt…
    prompt_ref: agents/steward/nightly-steward.md   # prompt bodies co-locate with their agent (§2.1)
    degraded: manual           # manual | skip | inline — behavior when host has no cron
  - id: sync                   # (kb's, shown here for the exec shape)
    expr: "*/5 * * * *"
    exec: kb sync --all        # …or mechanical work: the harness cron runs a
    degraded: manual           # program directly. `exec` and `agent`+`prompt_ref` are mutually
                               # exclusive per entry (lint-enforced). A bare command is provided
                               # by the capability's tool install (§2.4); a capability-relative
                               # path runs via the zero-install runner. exec programs are
                               # deterministic-only — they never call an LLM (§2.4); failures
                               # surface via files/exit codes, not by summoning an agent.
                               # An exec entry names no agent, so the job is HOSTED BY the
                               # agent that owns the capability's other cron entries (the front
                               # agent when it declares none): nothing but the scheduler runs
                               # it, and a capability's jobs staying in one place is what
                               # keeps the removal walk and §5.5's single-owner check
                               # enumerable

skill_prefix: wt-              # OPTIONAL: what ids install under (§2.1). Absent or empty
                               # means the capability id. Ids stay bare; the prefix is
                               # applied once, by the tool, and never doubled

kb:
  zones:                       # grants requested into the target base at install (§4.3)
    - path: "actions/**"       # a zone must ALSO be declared in the base's .kb/base.yml:
      owner_agent: steward     #   an undeclared directory is invisible to every verb
    - path: "projects/**"      #   (find and lint both return nothing, at exit 0)
      owner_agent: steward
```

The manifest's fields are exactly `id` · `version` · `tags` · `summary` · `depends` · `cron` · `skill_prefix` · `kb`. Skills and agents are not listed: they are found by presence in the package (below).

(No `onboarding` or `mod_example` field — `ONBOARDING.md` and `MOD.example.md` sit at fixed paths, found by convention. A manifest field would be a pointer to a constant, which nothing needs; the *presence* of `ONBOARDING.md` is itself the signal that a capability has an interview.)

**Skill scoping (normative):** a skill is found by presence, not declared. `skills/<id>/SKILL.md` at the package root goes to the agent the capability is given to — the harness's front agent (`main`) unless the install names another; `agents/<agent>/skills/<id>/SKILL.md` goes to that agent only. Skill ids are unique across the package, and the entry skill named after the capability (§2.5) may live in either place. An agent loads exactly the skills it is given: its own, and those its `AGENTS.md` `skills:` lines grant (§2.3). This is the anti-pollution rule: ten installed capabilities must not mean every agent carries fifty skills' worth of context. A capability never *has* an agent in the sense of running inside one — agents get skills from capabilities. Another capability's skill reaches an agent only through a `<capability>/<skill-id>` line in that agent's `skills:`: the consumer lists it and the provider never names its consumers (RFC-009). A capability named this way is installed first without being listed in `depends.capabilities`, and a file that only a non-main agent reads and that references a foreign skill without such a line is a lint error.

**`skill_prefix` (normative):** the one field that shapes a name. It exists because two families needed it, not one: `capability-lifecycle` declares `capability-` (ten skills whose ids would otherwise repeat their capability) and `work-tracker` declares `wt-` (a two-word id makes the default prefix unwieldy on every skill it touches — `work-tracker-capture`, `work-tracker-schedule`); `kb` exercises the default. Both the kit linter and the install tool machine-read it — rule of two satisfied on both counts. Absent or empty means the capability id, so most capabilities never write it.

> **Amendment (2026-07-29).** This paragraph previously justified the second declarer by *stutter*: `gtd-capture` + `capture` = `gtd-capture-capture`. That was true of `gtd-capture` and is **not** true of its successor — `work-tracker-capture` does not stutter, it is merely unwieldy. The field still has two independent declarers, so the rule-of-two claim stands unchanged; only the reason for the second one is restated. Recorded rather than find-replaced, because quietly rewording a firm position is what §8's discipline exists to prevent.

Deliberately **absent** from v0.1 (deferred by rule-of-two, listed so nobody "helpfully" adds them): a `provides` surface graph, a hooks/events vocabulary, per-capability permission grants, model/cost hints. The moment two capabilities need to compose mechanically through one of these, it gets an RFC and a schema.

**What comes from another repo (normative).** The full name is three parts, `<owner>/<repo>/<name>[@<ref>]`, on GitHub:

- **A skill** — in an agent's `skills:`, or in a skill's `metadata.aos.requires` when that skill needs it wherever it lands. The skills.sh CLI downloads it to `vendor/`; it is linked as its author ships it, never rendered and never origin-tagged. A skill that reads files outside its own folder cannot be declared this way.
- **A capability** — in `depends.capabilities`, or named by the user. Its folder is copied to `vendor/capabilities/<id>/`, which is a source root: from there it renders, installs and upgrades like any other. The full name is written once; every other reference uses the id, and one household gives an id to one capability. A repo the household already has as `upstream/` or `personal/` is used in place.

Both are pinned to a commit, staged, and put live only on the user's yes, which auto-accept never gives: it is a stranger's text and code. A capability is read in full first, because it can bring agents, jobs, servers and a tool. A short name never reaches the network.

### 2.3 Neutral agent: `agents/<agent>/AGENTS.md`

Some capabilities ship an agent (Hermes profile ≈ NanoClaw group ≈ OpenClaw agent ≈ Claude Code sub-agent). An agent is a folder `agents/<agent>/`: the folder name is the agent's id, `AGENTS.md` is the agent itself, its job prompts sit beside it, and its private skills live under `skills/`. The frontmatter carries **only what all first-tier harnesses can express**; everything else is an adapter patch (`adapters/<harness>/agents/<agent>.patch.yaml`).

```yaml
---
model_class: fast | balanced | deep    # installing LLM maps to a concrete model per cheat-sheet
tools: [fs.read, fs.write, shell, web] # neutral vocabulary; installing LLM maps or drops with a warning
workspace: own | shared        # own ⇒ its own profile/group; shared ⇒ runs in the main agent's context
skills:                        # skills granted from OUTSIDE this agent's folder
  - work-tracker               #   <skill-id>: a root skill of this capability
  - kb/route                   #   <capability>/<skill-id>: another capability's root skill
---
The maintainer of the commitments backlog: overdue, expiring, stalled, repeatedly
rescheduled. Bookkeeping silently; asks before changing what the user committed to.
```

The frontmatter is wiring; the body is the system prompt. The agent's own `skills/` need no line — they are its own. A `<capability>/<skill-id>` line is the consumer's grant (RFC-009): the provider never names its consumers, and the capability it names is installed first without appearing in `depends.capabilities`. There is no default grant: an agent gets exactly the skills its `AGENTS.md` lists plus its own.

No provider names, no effort/permission fields, no harness-specific tuning in the neutral file — research showed those diverge materially and pretending otherwise produces silent misconfiguration.

The folder name is the capability-local id, not the shipped identity. It reads like a final name and is not one: the name a harness sees is computed the same way a skill's is (§2.2, §5.5), so an author names the folder `steward` and the install materializes `wt-steward`. Prose that needs to name it writes a slot, never the computed result (§2.5).

### 2.4 Harness-native code: capabilities ship software

Some capabilities are not prompts-plus-conventions — they are, in meaningful part, **code**. The flagship example is the **permission gate** (§7, build 8): per-group/per-user/per-task access control over inbound messaging (in one live Hermes WhatsApp deployment: some groups open to everyone but only for a specific task, some groups restricted to specific users, everything else blocked by default). Several collaborators have independently built or patched exactly this — which is the argument for packaging it.

The contract:

- **Shipped software is standalone.** A capability's code is an encapsulated, self-contained program invoked across a **process boundary** (CLI, stdin/stdout, exit codes) — never linked into the harness. Write your gate in Python; when it installs into OpenClaw (TypeScript), the OpenClaw hook is a thin shim that *calls* your program. Language is the author's business; the protocol is the interface. A plugin that only works linked into one harness's runtime has failed this rule and says so in its support matrix.
- Harness-native shims live in `adapters/<harness>/plugins/`, installed only on that harness (the cheat-sheet tells the installing LLM where it goes). The neutral part of such a capability (the *policy* — rules format, onboarding that captures them, docs — and the standalone program itself) stays harness-neutral; only the thin hook/shim is per-harness.
- **Hook where possible, patch where necessary.** If the harness exposes a hook/middleware surface, the plugin uses it. If not, the capability may carry a **maintained patch** against the harness — with the standing obligation to upstream it as a PR and delete the patch when it merges. Patches are declared in the adapter dir (`patches/` + the upstream PR link), so `doctor` can warn when the harness version drifts from what the patch targets. A patch may also be **agentically applied**: the install briefing can instruct the installing LLM to add a missing harness function (e.g. a gateway verb the capability needs) rather than shipping a static diff — the same upstream-PR obligation and drift-warning discipline apply.
- **Capability tools — the canonical deterministic executor.** A capability whose skills contain deterministic checklists (schema validation, glob matching, table lookups, index maintenance) SHOULD ship them as one bundled tool rather than prose-executing them per skill — as entry-skill `scripts/` (the minimal form, run via the ecosystem's zero-install runner) or, once it outgrows a single file, as an **installable package under `capabilities/<id>/tool/`** whose install step the briefing documents (e.g. `uv tool install --from <aos_home>/upstream/capabilities/kb/tool` → a real command on PATH; recorded in the lockfile, uninstalled at removal): prose-executed glob math is what LLMs fumble silently, and one discoverable `--help` beats five checklists. The boundary: **the tool performs deterministic operations only — it never calls an LLM and never invokes an agent**, with one exception in one tool, `aos-cap adapt` (§3.2, §9). The dependency arrow points one way (skills call the tool); the tool reports back through exit codes, stdout, and files — files are the async message bus (a conflict becomes a review-queue block, not a callback). Per-harness variance is **composition at install time** — the cheat-sheet tells the installing LLM how to wire the cron line, env, and an optional notify wrapper around the call — never a plugin API inside the tool. There is deliberately no kit-level helper tool (RFC-004): tools belong to capabilities.

  A corollary the build phase made concrete: **where a contract is mechanically decidable, its one implementation belongs in the tool, and everything else imports it.** `capability-lifecycle`'s tool owns the computation of every installed name (§2.1, §5.5), the collision gates, the manifest schema and the mechanical render; the kit's own linter *calls* those functions rather than reimplementing them. Two implementations of one rule is the failure this closes — they agree until they quietly do not, and the disagreement surfaces as a name that installs differently than CI predicted. The rule reads the same in both places because it is the same code.
  **A further corollary: a capability's tool may read the installed cheat-sheet's frontmatter at run time (§5.2)** — the per-harness knowledge stays data in the sheet, never code in the tool.
- The capability's README carries a **support matrix** — the honesty rule: a capability claims a harness only if someone actually runs it there, and marks each harness `hook` / `patched` / `unsupported` so users know what they're installing.

No portable hook contract exists in v0.1, deliberately: the ecosystems' hook models are incompatible (§1.3), and an abstraction over them today would be fiction.

### 2.5 The capability lifecycle: briefing, then building blocks

A capability is the composition of **five building blocks** around one use case or infrastructure need: **skills** (knowledge agents load), **agents** (personas that run scheduled or delegated work), **tools/scripts** (deterministic executables, §2.4), **crons** (timed jobs, agent-type or exec-type), and **patches** (harness modifications, §2.4). The capability directory is how they ship together; after installation, only the building blocks exist in the harness.

Two lifecycle roles follow:

- **`CAPABILITY.md` is the installer's briefing.** The installing LLM (§5) consumes it to materialize the building blocks *with understanding* — why each agent exists and how it should be shaped on this harness, why each cron runs when it does, which agents get which skills. Once materialization is done, the document's job is done: it is not loaded at runtime, and operator knowledge does not belong in it.
- **The entry skill is the runtime face.** Every capability ships a skill named after itself (`skills/<id>/`) — deliberately small: the philosophy in a few lines, where things live, the mechanics map, and pointers to the focused skills and tool verbs for each job. Its description is the capability's broad front door (any intent in the capability's domain that doesn't match a narrower skill); the focused skills keep narrow triggers. This matters most for infrastructure capabilities, which have no obvious user-facing verb: the entry skill is the one thing an agent can always "hold" to understand how the pieces play together. `BOOTSTRAP.md` and the capability-lifecycle skills point at it as "start here" (an aos-side rule — cheat-sheets stay lean, §5.2). It is also the one documented exception to action-oriented naming (§2.1): named after its capability, it carries a domain noun, and it installs under that name verbatim — never prefixed into a stutter.

---

## 3. Overlay & onboarding — the inviolable contract

Personalization is the whole product — it's the reason nobody shipped this layer before us. This section is the one part of the architecture that is **inviolable**: every other contract may evolve by RFC; breaking this one breaks every user's install.

### 3.1 The overlay: the `personal/` root, mirrored paths

A user's personalization lives at **mirrored capability paths inside their `personal/` root** — one private git repo in the **aos household** (`<aos_home>` — the aos home: `aos-cap --home`/`$AOS_HOME`, else `~/aos`; not your home directory), sibling to a pristine clone of the capabilities repo:

```
~/aos/                         # the household — a plain directory, itself never a git repo
  upstream/                    # the kit clone: pristine, contributor-shaped; nothing personal
                               # in it, ever — not even untracked files
  personal/                    # the user's ONE private repo — "my aos, as built"
    MOD.md                     # global: identity, timezone, working hours, sacred time, red lines
    capabilities/work-tracker/ # personalized twin of upstream/capabilities/work-tracker/
      MOD.md                   # this user's nuances for work-tracker
  rendered/                    # build output: machine-local, never committed
    work-tracker/skills/...    # the live render (§3.2) — what harnesses link to (§5.3)
    .staging/work-tracker/     # the only place a render is written; live via `aos-cap swap`
  .aos/                        # machine-local state at household level, outside every repo
    installs.lock.yaml         # what's installed where: versions, source roots, links, hashes
    kb-registry.yaml           # kb's registry of every base (§4.1) — machine-local, not overlay
    kb-principal.yml           # kb's principal list — who authors writes on this machine
  <org>/                       # future seam: further source roots ("distributions") as siblings
```

**Resolution (normative):** a short capability id resolves to the installed capability when it is installed; otherwise to the same repo as the referencing package, then `personal/`, `upstream/` and `vendor/`. A personal package shadowing an upstream id is reported loudly at install and upgrade, never silently preferred, and the lockfile records which root a capability came from. Further sibling roots (`<org>/`) are illustrative — how a third root is registered is out of scope for v1 (§1.1).

Vocabulary: sibling source roots (`upstream/`, future org roots) are **distributions**; `personal/` is **your instance** — it syncs across machines via its private remote (`.aos/` and `rendered/` are machine-local). `personal/` also holds the user's own private capabilities as full §2.1 packages — their sources, never their renders. **The render** is build output: the §3.2 transform writes it only to `rendered/.staging/<id>/`, the diff of the live render against the staged one is the gate (§3.4), and `aos-cap swap` puts it live at `rendered/<id>/` (the replaced render goes to the OS trash) or `aos-cap discard` drops it. The live render is what harnesses link to (§5.3), and the lockfile hashes it; a new machine re-installs from source, version and `MOD.md`. Renders stay out of `personal/` so that one household path means one thing — never a render for one package and the source of another — and the live harness never runs code linked out of the user's repo.

`MOD.md` format: markdown with typed YAML frontmatter. Frontmatter = onboarding answers, validated against the questions in the capability's `ONBOARDING.md` frontmatter — the questions *are* the allowed-frontmatter definition, so there is no second schema (agents mutate keys reliably); body = free-text nuance injected as prompt context (humans write prose). At install the user's `MOD.md` is seeded from the shipped `MOD.example.md`, then the interview fills it. Example:

```markdown
---
capability: work-tracker
onboarded_version: 0.1.0
answers:
  deep_work_windows: ["Sun-Thu 09:00-12:00"]
  min_block: 45m
  calendar: work-google
secrets:
  google_token: {store: hermes-env, key: GOG_OAUTH_TOKEN}   # reference only — never the value
---
Never schedule over kids pickup (17:30). Prefer batching calls on Tue/Thu.
```

**The invariant (normative, CI-enforced):**

The **user-owned overlay family** is: every `MOD.md` (global + per-capability).

1. Upstream never ships, writes, or merges into any overlay-family path. CI rejects them in PRs to the shared repo.
2. Onboarding writes **only** overlay-family files (and harness secret stores — see below). One carve-out: a capability's tool may keep its own machine-local state under `<aos_home>/.aos/`, written only through that tool (e.g. `kb config set principal.id=`) — an install or interview never hand-writes it, and never part of the overlay.
3. Every render/merge treats the overlay family as input, never output — except the explicit round-trip in §3.3.

Rule 2 governs the *interview*: it writes only overlay-family files (and harness secret stores, and a tool's own `.aos/` state through that tool). Installing the capability that owns the interview materializes artifacts like any other capability (§5.3) — its context block into the front agent's identity file is an install-time write, not an interview write.

How a user's `MOD.md` files are versioned is resolved (proposed, closing after dogfood — **RFC-005**): they are committed in the `personal/` repo, auto-committed by the lifecycle skills after every MOD write. Renders are not committed anywhere (§3.1).

**Secrets** are stored as references `{store, key}` only; actual values go into the harness-native store named by its cheat-sheet (the `.env`-family: Hermes root/profile `.env`, OpenClaw's global `.env`, NanoClaw's checkout `.env`, Nanobot's `nanobot.env` — installs never write harness credential state such as Hermes `auth.json`). A `MOD.md` — and the whole `personal/` repo — can be shared, synced, or committed without leaking credentials.

### 3.2 Install flow: interview → MOD.md → transform

Installation of a capability proceeds:

1. **The interview runs first.** The `capability-onboard` skill (capability-lifecycle, `tags: [infra]`) interviews the user, driven by the capability's `ONBOARDING.md` (frontmatter questions + body script) — the questions are exactly the nuances the capability needs. Interviews are **re-runnable and diffable**: re-running asks only missing or `re_ask`-triggered questions; `--refresh` re-asks everything and shows a diff before writing. Nothing self-deletes.
2. **Answers create the overlay.** Typed answers land in `MOD.md` frontmatter; prose nuances land in the body.
3. **The template becomes the page.** The *original* capability (never edited) plus `MOD.md` produce the personalized artifacts — adapted skills, agent definitions, schedules, context blocks. Whole artifacts are written to `rendered/.staging/<id>/`, gated, put live at `rendered/<id>/` (§3.1) and **symlinked** into the harness per its cheat-sheet (§5.3); in-file injections (context blocks, cron registrations, env lines) stay harness-native. **The transform has two halves.** `aos-cap render` fills every value and name: `{{mod: key}}`, `<aos_home>`, `{{skill:}}`, `{{agent:}}`, `{{tool:}}`. The user's *prose* is woven in by judgment, and only into units marked for it — `metadata.aos.adapt: true` in the skill, or `adapt:` in the user's `MOD.md` — and only into their bodies; `swap` refuses an edit anywhere else. `aos-cap adapt` does the weaving with one call to the harness's own model per unit: it has no tools, it returns a list of exact replacements, and all of them apply or none does. It also names each statement it left out and why, and the gate shows that. A harness whose cheat-sheet has no `one_shot` row leaves the weaving to the installing agent. So a typed answer reaches a skill only through its slot. The bookkeeping is deterministic: `installs.lock.yaml` records versions, links, and hashes of every materialized artifact, and every install/upgrade is presented as a reviewable diff before it lands.

### 3.3 Round-trip: edits flow back to MOD.md — and sometimes onward, upstream

Users will tweak their installed (rendered) capability directly — that is normal, not drift. The contract: **whenever the user changes their installed capability, the change is also captured back into `MOD.md`** — `MOD.md` *specifies what this user changed from the shipped defaults* — current desired state, which the agent re-applies — and the capability-lifecycle `capability-evolve` skill is its named write path (it applies the change *and* records it as part of the same edit, or captures hand-edits on demand, using the lockfile hashes to detect what changed). **Writes edit in place**: one statement per subject, rewritten when it changes and removed when the setting returns to the shipped default — never a second entry contradicting the first. History is not `MOD.md`'s job; `personal/`'s git log holds every prior state (§3.1). `MOD.md` therefore remains the single durable source of truth for personalization; the rendered install is always reconstructible from `(original × MOD.md)`.

The overlay also has an **exit side**. A MOD statement whose mechanism would serve other users is *promotable*: the agent extracts the generic mechanism (a `{{mod:}}` slot plus an `ONBOARDING.md` question, or a plain fix — the importer's mechanism/nuance split at statement granularity; the user's literal nuance text never ships) and offers a contribution — judgment is signal-gated and thresholds live in §9. Once an upgrade lands the upstream version that covers the statement, the now-redundant statement is **retired**: shown as a diff, user-confirmed, written only through the evolver. Promotion is user-driven and PR-shaped; the §3.1 invariant is untouched — overlay-family paths still never enter upstream.

### 3.4 Upgrade flow: re-render, guided by the overlay

On `aos update` (kit-wide by default, per-capability on request; one procedure at two scopes):

1. Pull the new upstream version into `upstream/` (a `git pull` from the canonical remote — which by construction cannot touch `personal/`, a different repo in a different directory).
2. Verify against the lockfile hashes: uncaptured hand-edits found → fold them into `MOD.md` first (§3.3 — the overlay states current truth before it is re-applied). A fold that captures a *beyond-slots* (mechanism-shaped) edit is also the moment the §9 promotion judgment fires. **Commit the fold before step 3** (the persist hook), so `personal/`'s history records what the user had changed before the re-render runs.
3. **Re-render**: fresh upstream × `MOD.md` — the same transform as install — written into `rendered/.staging/<id>/`. The current install is a drift *source* (step 2), never a merge *input*: reconstructibility (§3.3) is the whole point of the overlay.
4. **The review gate is the diff of the live render against the staged one**, so files the re-render added or dropped show too: `aos-cap swap` = accept (the replaced render goes to the OS trash); `aos-cap discard` = decline, the live render untouched. A render's safety net is the gate before a swap and the trash after one; `personal/`'s history is the safety net for what the user wrote, and harness-native snapshots, where a harness offers them, are additive. The lockfile is re-hashed after.
5. **Retirement pass** (§3.3): fresh upstream now covers a MOD statement (a new interview question, or behavior baked in) → offer to retire it.

This is problem E (§1.3) answered: `git pull` brings new capabilities and improvements; re-applying the overlay keeps personalization intact. The honest risk — re-render fidelity (silently dropped nuances or dropped upstream fixes) — is tracked in Appendix B with a concrete falsifier, and the diff gate exists precisely because the transform is not deterministic.

The whole of §3 in one picture — **the load-bearing contract**. The template is upstream and never edited; `MOD.md` is yours and upstream never touches it; the *page* is always reconstructible from `template × MOD.md`:

```mermaid
flowchart LR
    T["<b>Template</b><br/>capability as shipped<br/>(upstream, read-only)"]
    M["<b>MOD.md</b><br/>your nuances<br/>(you own it; upstream never writes it)"]
    P["<b>Page</b><br/>render in rendered/<br/>(build output; harness symlinks to it)"]

    T -->|"install / update"| X(("LLM<br/>transform"))
    M --> X
    X -->|"diff-reviewed,<br/>hashed into lockfile"| P
    P -.->|"you tweak the install →<br/>captured back (round-trip, §3.3)"| M
    M -.->|"generally useful? promote<br/>the mechanism (§3.3, §9)"| T2
    T2["<b>Template v2</b><br/>author's next release"] -->|"aos update"| Y(("LLM<br/>re-render"))
    M --> Y
    Y -.->|"upstream fixes in,<br/>nuances preserved"| P

    style M fill:#FCE9EF,stroke:#A61E4D
    style T fill:#EEF3FF,stroke:#001F5C
    style T2 fill:#EEF3FF,stroke:#001F5C
```

---

## 4. Knowledge bases: registry, routing, authorization

The KB is the most load-bearing infrastructure capability: nearly every use-case capability reads or writes one. v0.1 supports **multiple KBs per user** — a KB instance is called a **base**, and a base is a repo (`base == repo`): work, personal, management, per-client… (The capability id stays `kb`; "base" is the noun for one instance.)

### 4.1 The registry: `kb-registry.yaml`

Machine-local (lives at `<aos_home>/.aos/kb-registry.yaml` — not overlay; upstream never touches it; only `kb init`/`kb adopt` create it; missing → error naming the path):

```yaml
default: personal
kbs:
  - name: work
    path: ~/work-kb
    remote: git@...
    sync: rebase-5min          # rebase-5min | manual | none
    audience: shared           # shared | private — drives authorization (§4.3)
    purpose: >
      Acme company knowledge: product, customers, marketing, engineering.
    routing:                   # deterministic hints, evaluated before any LLM call
      channels: ["slack:*", "linear:*"]
      keywords: [acme, customer, pipeline]
  - name: personal
    path: ~/personal-kb
    audience: private
    purpose: Personal ops, relationships, life admin, drafts.
    routing:
      channels: ["whatsapp:*", "telegram:*"]
```

Capabilities never name bases directly: a capturing skill invokes kb's route skill, which resolves the destination. (A manifest MAY declare abstract `kb.writes` intents as routing hints — currently unexercised by any built capability; the field stays in the schema as prose-documented, consumer-pending.)

The registry is the *user-side* registration of a base (path, sync mode, routing hints, which one is default). The *base-side* machine configuration — its zones, types, state cap, layout version — lives in the base's own `.kb/base.yml` and travels with the repo (design/kb-methodology.md). One field exists on both sides deliberately: **`audience` is declared in `.kb/base.yml`** (so a shared base's shared-ness is visible to every member pulling it) **and mirrored in the registry; the effective audience is the more restrictive of the two.** A user may treat a base as more shared than it declares, never less.

### 4.2 Routing: rules first, LLM above a confidence bar, never block capture

Resolution order for every KB write:

1. **Explicit tag wins** — user prefix ("work: …") or a capability-supplied hint.
2. **Deterministic rules** — source channel/agent binding, then keyword/entity match against each KB's index. String matching; no model call.

**Before any of it: the candidate set.** The router only ever considers KBs the writing subject (agent/capability) holds a `route-into` grant for (§4.3). Authorization shapes routing, not the other way round — a KB the subject may not write to is invisible to every routing step, including the LLM classifier and the uncertain-fallback (whose "default" is the default *among the subject's writable KBs*).
3. **LLM classification** — a single cheap call with the registries' `purpose` fields as rubric, returning `{kb, confidence}`. Used only above a confidence threshold.
4. **Uncertain → default KB's inbox**, frontmatter-tagged `kb_routing: uncertain`, queued for the nightly drain to re-route with review.

```mermaid
flowchart TD
    W["KB write (abstract intent)"] --> C0["Candidate KBs =<br/>only those the subject may route-into (§4.3)"]
    C0 --> Q1{"explicit tag?"}
    Q1 -->|yes| DONE(["write to resolved KB"])
    Q1 -->|no| Q2{"deterministic rule match?<br/>channel / keyword"}
    Q2 -->|yes| DONE
    Q2 -->|no| Q3{"any candidate<br/>a shared KB?"}
    Q3 -->|"yes — LLM may never<br/>route into a shared KB"| DEF["default KB inbox<br/>status: uncertain"]
    Q3 -->|"no — all private"| L["LLM classify<br/>(private KBs only)"]
    L --> Q4{"confidence ≥ bar?"}
    Q4 -->|yes| DONE
    Q4 -->|no| DEF
    DEF -.->|"nightly drain re-routes;<br/>moves into a shared KB need approval"| DONE

    style DEF fill:#FFF3E0,stroke:#B07300
    style DONE fill:#E8F5E9,stroke:#1B5E20
```

Principle (inherited from the capture-inbox pattern that already runs in production): **capture latency is sacred**. Routing is allowed to be wrong cheaply and corrected asynchronously; it is never a synchronous "work or personal?" prompt in the capture path. The one hard safety property the diagram makes visible: **no path leads from the LLM classifier into a shared KB** — machine judgment only ever chooses among private KBs; anything touching a shared boundary is rule-matched, explicitly tagged, or human-approved.

### 4.3 Authorization: routing's twin

A misroute across a privacy boundary is not a bug, it is a trust-terminating event — a personal health note synthesized into a KB colleagues pull. Routing therefore sits on top of an **access-control layer**, and it is the same shape as the inter-agent permission gate (§7, build 8): **subjects** (agents, capabilities) × **objects** (KBs, zones) × **verbs** (read, write, route-into).

Normative rules in v0.1:

- **`audience: shared` KBs accept LLM-routed writes never** — rule-matched or explicitly tagged writes only. The classifier may only choose among `private` KBs.
- Zone ownership (the maintainer-zone table each KB's `AGENTS.md` carries — §4.4) is authorization data: a capability's declared `kb.zones` are grants, appended at install time, revoked at removal.
- The **permission-gate capability** (build 8, §7) implements this same model at the messaging/tool-call layer — one live implementation already exists (the Hermes WhatsApp gate). This section defines the shared vocabulary so KB routing and inbound gating don't grow two incompatible ACLs.

### 4.4 The base engine: store, curation, state

A base is a **governed file system with a lifecycle**, organized around three pillars — the engine contract the kb capability provides:

1. **Store** — the structured knowledge itself: immutable `_raw/` sources (sha256 dedup, scoped per principal) and the **wiki pages** (entities, concepts, projects…) with `[[wikilinks]]` and frontmatter, plus the grants and schema that govern them. The doctrine of the wiki pages is **current truth only**: a page states what is true *now*; when a fact changes, the line changes — history is git, and a page's `## Timeline` (added only when a page needs one) is an append-only ledger of *events that happened*, never a museum of old facts. The one unresolved-state marker is `Contested` (a recorded disagreement *is* current truth).
2. **Curation** — the loop that keeps the store trustworthy: capture → catalog (mechanical, instant) → skeptical promotion into wiki pages (**default-empty**: promotion writes nothing without a logged justification), plus lint hygiene and the answers-filed-back loop from recall. Curation has two named write modes: *fast capture* (raw now, promote async — capture latency is sacred, §4.2) and *deliberate ingest* (synchronous, user-invoked).
3. **State** — one small, hard-capped, rewritten-in-place `.kb/state/<principal>.yml` per person: the rolling **attention window** ("where is my head on this subject") — one-line items pointing into the wiki pages, never bodies. It exists because attention is the one thing a scan of the files cannot recompute. Any agent cold-starts by reading the state of the bases it is registered into, private first.

Around the pillars: `.kb/base.yml` (the base's machine-readable configuration — types, zones, caps, layout version, curation mode — which the capability's `kb` tool reads and enforces), the grants table in `AGENTS.md` (§4.3; also the zone-registration mechanism other capabilities append to), **one `.kb/pending/` queue** (five kinds, `waits_on: agent|human` — and a queue file is only justified where the work item has no artifact of its own, which is why a refusal and a sync conflict are the only two entries that are not pointers), one Archiver agent serving all of a user's bases (it must see across bases to propose cross-base moves; shared-base writes remain review-gated), and the **`kb` tool** — the capability-shipped deterministic executor (§2.4) for catalog/state/lint/search/sync operations. **Git is the audit trail** — every write is its own commit, author = the human principal, committer = the acting agent — so there is no log file, and **git is the archive** — `kb archive` is a `git rm` carrying a reason, so there is no graveyard directory.

**The kb capability *is* the methodology** (lineage: Karpathy's LLM-wiki pattern, extended). v0.1 ships no pluggable methodology seam — that abstraction was speculative machinery this spec's own rule-of-two forbids; the registry's lineage field is retired with it (a forward-compatibility line nothing read), and a genuine second methodology is an RFC-level event that pays for the seam when it is real. The full engine design — the base tree, page schema, lifecycle, curation loop, state mechanics, retrieval — is in [design/kb-methodology.md](design/kb-methodology.md); the routing + access-control layer on top is in [design/kb-authorization.md](design/kb-authorization.md).

`kb init <name>` interviews, writes `.kb/base.yml`, scaffolds, and registers a base. `kb adopt <path>` registers an **existing** tree, runs the linter, and reports divergence — it never rewrites anyone's live knowledge base. Honest scoping note: for a single user with a single private base, the routing and grants layers are the degenerate case — plain ownership prose; they earn their machinery exactly when bases multiply or an audience shares one. And a known ceiling, stated plainly: structure-navigation plus BM25 over files carries a curated base to roughly ten thousand pages; past that, the sanctioned escape is **rebuildable derived caches** (`.kb/cache/`, gitignored — delete it and lose nothing), never a store that outranks the files.

## 5. Installation: the harness installs the batteries

### 5.1 The LLM is the installer

**Firm position: installation is performed by the harness's own agent, not by external installer code.** A capability *encapsulates its installation* declaratively — its manifest and files say **what must exist** ("this needs its own sub-agent/persona", "this runs nightly at 23:00", "the main agent must know this context", "this secret goes in your store"), never *how* to create it. Two knowledge sources meet in the middle:

- **The harness understands part of the lingo natively** — it knows its own primitives and its own filesystem.
- **The kit ships a per-harness cheat-sheet** that teaches the rest: how *this* harness expresses "agent", "schedule", "context injection", "secret store".

The install is then a conversation the harness agent has with the capability's declarations, `MOD.md`, and the cheat-sheet — the same agentic transform as §3.2, extended to the wiring itself. One neutral capability, four first-tier harnesses, no installer code — the cheat-sheet is the only per-harness thing, and it is *knowledge*, not a program:

**The lifecycle is itself a capability.** `capability-lifecycle` (build 13) ships the install/upgrade/remove/evolve skills (materialized into the harness at bootstrap, so day-N operations trigger real skills), the overlay mechanism (§3), the manifest parser, and the lockfile bookkeeping tool `aos-cap` (§5.4 — the lockfile is the tool's file; agents call verbs, never edit the YAML). `BOOTSTRAP.md` is a warm stub: prerequisites (git and `uv` — `uv` is **required**, it carries the bookkeeping tool), household creation (a plain clone of the kit into `~/aos/upstream/` — **not** a fork: a fork is a public write to the user's account, which §5.4 gates behind their explicit approval, so the agent may *offer* one and never perform it — and `personal/` git-init with a private-remote offer, before the first interview), one inline install of capability-lifecycle (the only chicken-and-egg break), hand-over. BOOTSTRAP also defines the install *experience* — welcome and explain before anything runs, tone contract in the entry skill's Experience section, the diff gate as the standing safety net rather than repeated consent prompts.

```mermaid
flowchart LR
    CAP["Capability<br/>neutral declarations<br/>(skills · agents · crons · zones)"] --> LLM(("harness LLM<br/>installs"))
    MOD["MOD.md<br/>your nuances"] --> LLM
    CS["cheat-sheet<br/>capability-lifecycle entry skill<br/>reference/harness-&lt;harness-runtime&gt;.md<br/>(knowledge, not code)"] --> LLM
    LLM --> H1["<b>Hermes</b><br/>profile · cron/jobs.json<br/>· AGENTS.md block"]
    LLM --> H2["<b>NanoClaw</b><br/>group · workspace skills<br/>· CLAUDE.md block"]
    LLM --> H3["<b>OpenClaw</b><br/>agent · HEARTBEAT.md<br/>· workspace md"]

    style LLM fill:#E8F5E9,stroke:#1B5E20
    style CS fill:#FFF3E0,stroke:#B07300
    style MOD fill:#FCE9EF,stroke:#A61E4D
```

### 5.2 Cheat-sheets: the adapter is knowledge, not code

`capabilities/capability-lifecycle/skills/capability-lifecycle/reference/harness-<harness-runtime>.md` is the kit's per-harness knowledge artifact — the *cheat-sheet*, shipped inside the capability that uses it. The **harness runtime** is the agent program hosting the install, and the file is named after it: Hermes → `reference/harness-hermes.md` · NanoClaw → `reference/harness-nanoclaw.md` · OpenClaw → `reference/harness-openclaw.md` · Nanobot → `reference/harness-nanobot.md` · Claude Code → `reference/harness-claude-code.md` · OpenCode → `reference/harness-opencode.md` (paths relative to the entry skill). (The kit itself has no runtime — §1.1; `<harness-runtime>` always names the harness's.)

The harness `aos-session` drives is recorded once: `aos-cap harness set <runtime>` writes `{harness, sheet, cli}` to `<aos_home>/.aos/harness.yml` (machine-local, §3.1). The lifecycle render ships every sheet: one household can serve several harnesses.

Each sheet is markdown with a schema-checked frontmatter — content for the installer plus a machine-readable record a capability tool can query at run time (§2.4). Frontmatter keys: `harness`, `status` (verified | research-drafted), `source` (what it was checked against), `rules`, `files`, `mapping`. `mapping` carries exactly 17 rows: the ten aos concepts (`agent`, `main`, `skill`, `cron`, `context_block`, `secret`, `config`, `hook`, `session`, `plan_mode`) and the seven `depends.host` words that are not already a concept (`messaging.inbound`, `messaging.outbound`, `voice.stt`, `voice.tts`, `calendar.read`, `calendar.write`, `email`); `cron` and `secret` each answer their own host word. A row has `primitive` (+ `where`, + only the verb one template can hold) or `support: via | none | unknown` (`via` names what to install; `unknown` on a `required` host word asks the person, never refuses). Degraded wiring derives from the mapping: a `manual` cron entry becomes a prompt-invocable skill placed at `mapping.skill.where.agent` of the owning agent; `inline` folds into `mapping.cron.edit`, or recreates the job when `edit` is `support: none`.

Required body sections:

- **Primitive mapping** — what "agent" means here (Hermes: profile · NanoClaw: group · OpenClaw: agent + workspace · Claude Code: sub-agent), what "cron" means, what "context block" means, what "plan mode" means (the read-only staging mode STAGE→GATE→EXECUTE and §9 ride — native where the harness has one, prompt-enforced where it doesn't), with file locations and formats. The mapping table is the frontmatter's `mapping` block; prose stays.
- **Materialization guide** — where each artifact kind is written and how (the §5.3 table, in prose the LLM can follow).
- **Introspection guide** — how to enumerate what already exists on this harness (powers the importer, §6).
- **Secrets** — the native store and how references resolve.
- **Removal** — how to cleanly take a capability back out.
- **Feature notes** — which `depends.host` features exist here, and the degraded-mode translation when they don't. The feature table is the frontmatter's `mapping` block; prose stays.

Three rules govern how the cheat-sheet is used:

- **Aid, never gate.** Capabilities are self-describing prompts; the harness LLM can interpret them directly. The cheat-sheet only saves it re-deriving the mapping to its own primitives. A harness without one is still installable: the installer follows the **generic mapping contract** — map each §5.3 artifact kind to a native primitive by live introspection, honoring the §3.2/§5.4 invariants (operationalized in the capability-lifecycle no-cheat-sheet reference) — and may draft the sheet itself (diff-gated like any write); a self-drafted sheet verified by a real install is a ready-made contribution.
- **Loaded per operation, never standing context.** The installer loads the cheat-sheet at the steps that make mapping decisions — e.g. capability install, capability onboarding, upgrade re-render, import introspection, secrets handling, removal — not up front for the whole session.
- **Lean: the harness half only.** The aos-side install invariants (provenance formats, the lockfile, marker blocks, secret references, degraded-mode meanings, removal discipline) are defined once (§3.2, §5.3–§5.5, install-flow §4) and operationalized in the capability-lifecycle capability's contract reference (`BOOTSTRAP.md` points there); a cheat-sheet translates them to native primitives and must not restate them.

Terminology note: a capability's `adapters/<harness>/` directory holds its per-harness *content* (override patches, native plugins); the kit-level translation lives in the cheat-sheet. **There are no adapter programs anywhere.**

The research finding stands — harness primitives don't rhyme — but the consequence is a **richer cheat-sheet per harness, not per-harness code**. When the wiring genuinely can't be expressed as instructions — native hooks, patches — that's the §2.4 `plugins/` escape hatch, and the cheat-sheet tells the LLM where to put them.

The **installed name** (§2.1) is the same string in all four columns, and it is also the render directory's name and the render's frontmatter `name` — one identity end to end, so no harness needs a rename at materialization. An earlier draft prefixed only Hermes's link and left the frontmatter as shipped, which broke on every harness that keys skills by frontmatter name.

A `depends.host` entry states what the **harness can express**, not what the user has configured today — the cheat-sheet's Feature notes table is the answer, and probing live configuration is not. A supported-but-unwired channel installs (and the user is told what to set up); `required` stops an install only when the harness cannot express the feature at all. Reading it the other way turns §5.5's degraded modes into dead vocabulary, and refuses installs that would have worked.

The `depends.host` vocabulary is fixed and enumerated: `cron`, `messaging.inbound`, `messaging.outbound`, `voice.stt`, `voice.tts`, `calendar.read`, `calendar.write`, `email`, `secret`. Adding a word requires updating every cheat-sheet — deliberate friction that keeps the neutral surface small.

### 5.3 What the cheat-sheets direct the LLM to write

**Whole artifacts have one canonical home — the live render in `rendered/<id>/` (§3.1) — and harnesses receive symlinks to it, never copies.** The render holds the capability's skills and its agents (`rendered/<id>/agents/<agent>/` — `AGENTS.md` and job prompts), so the diff gate, `verify` and upgrade cover system prompts and cron prompts as they cover skills. The lockfile records each link as path→target and names its agent (structural: `verify` reports missing, re-targeted, dangling, or replaced-by-a-copy); the render's *files* carry the sha256s. In-file injections (context blocks, cron registrations, env lines) remain harness-native as below. Where a harness runs agents in containers (NanoClaw), its cheat-sheet requires a read-only mount of `<aos_home>/rendered` in the group's container config so links resolve.

| Artifact | **Hermes** | **OpenClaw** | **NanoClaw** | **Nanobot** |
|---|---|---|---|---|
| skill | symlink `~/.hermes/skills/<installed-name>` or `profiles/<p>/skills/<installed-name>` in the receiving agent's profile → the render | symlink workspace `skills/<installed-name>` → the render (per-agent workspaces scope each agent's skills) | symlink checkout `.claude/skills/<installed-name>` → the render (requires the `~/aos/rendered` ro mount); also the slash-command namespace; per-group scoping via the group config `skills` field | symlink workspace `skills/<installed-name>` → the render + each agent's `skills:` list |
| agent | profile dir `~/.hermes/profiles/<name>/` (directory-defined — `hermes profile create`; no `config.yaml` registry entry exists) | `openclaw agents add` — agent dir + own workspace (`SOUL.md`, `AGENTS.md`…) | agent group (per-group container): `ncl groups create` (v2) / registered via the main agent (v1) | `agents/<id>.md` (frontmatter + body-as-instructions) |
| cron | cron job via `hermes cron create` in the owning profile's home — provenance = `aos:<cap>:<id>` name prefix + job id in the lockfile (never a hand-written `jobs.json` field: the file is scheduler-owned and its `origin` key already means chat provenance) | `openclaw cron add` (Gateway-hosted; `cron/jobs.json` store) | `ncl tasks create` (DB-sweep task, v2) / `scheduled_tasks` via the main agent (v1) | `createScheduledTask` runtime tool (DB-backed; no config-file form) |
| context block | profile `SOUL.md` (identity) / `workspace/AGENTS.md` (working-dir instructions), inside `<!-- aos:… -->` markers | workspace bootstrap files (`AGENTS.md`, `SOUL.md`, …; sub-agents receive only `AGENTS.md`+`TOOLS.md`) | `instructions.prepend.md` → composed `CLAUDE.md` (v2) / group `CLAUDE.md` (v1) | the agent md body (no auto-loaded context file exists) |
| secret | `.env` (root or profile — `auth.json` is Hermes's own provider-credential state, never written by installs) | global `~/.openclaw/.env` (+ SecretRef; workspace `.env` blocks credentials) | checkout `.env` (+ OneCLI vault, v2) | `nanobot.env` + the config `env:` map |

Every artifact written during install is tagged with its origin (a frontmatter key, a marker comment, or — where the file is harness-owned, like Hermes `jobs.json` — a name prefix plus the lockfile record) so `doctor`, `remove`, and the round-trip (§3.3) can attribute it. The NanoClaw (one sheet covering v1 and v2), OpenClaw, and Nanobot cheat-sheets ship **research-drafted** — a shipped sheet is not a verified harness; the support-matrix rule below governs. The Claude Code sheet ships research-drafted and points the LLM at the native plugin/marketplace machinery (userConfig, plugin data dirs) rather than rebuilding it; the Codex sheet is verified by a real install. OpenCode is later (until then the capability-lifecycle no-cheat-sheet reference covers it).

**Support matrix rule:** a capability lists a harness in its README support matrix only if someone runs it there. Honesty over abstraction.

### 5.4 Guardrails: agentic install, honest bookkeeping

The installer being an LLM does not relax the discipline — it is *why* the discipline exists:

- Every mutation is **diff-previewed** before it lands in a live harness; a render is additionally gated by the diff of the live render against the staged one before it goes live (§3.4).
- Everything materialized is **recorded** in `<aos_home>/.aos/installs.lock.yaml` — at household level, spanning source roots (capability, version, source root, artifact paths, links, hashes).
- Every skill name is **gated before anything is written** (§2.1): the installer computes each installed name and refuses to proceed if one is already claimed — by another capability in the household, by a link the lockfile records, or by a skill the harness already has, aos-installed or not. The gate is deterministic (a tool verb, exit code 17), because "is this name taken" is not a judgment call.
- A render is written only to `rendered/.staging/<id>/` — `aos-cap render` refuses any other `--out` inside the household — and goes live only through `aos-cap swap`, which sends the replaced render to the OS trash. Rollback of what the user wrote is `git revert` in `personal/`.
- **Declarations decide placement.** The package layout (§2.1), `cron[].agent` and each agent's `skills:` lines say where every skill, job and link lands; there is no default grant — an agent gets exactly the skills its `AGENTS.md` lists plus its own. A capability can be installed on another agent than `main`: its root skills are linked there, while its tool, cron jobs and own agents exist once. the briefing says *how*, never *where*. A briefing that places something the manifest does not declare is a package defect and the install stops. Every lockfile link has exactly one owner: recording a path another entry already holds is refused.
- `aos-cap verify` reports drift (lockfile hash ≠ on-disk artifact) and link damage (missing, re-targeted, dangling, or replaced by a copy); the deferred `doctor` verb (RFC-004) will add degraded installs, orphaned artifacts, and patch/version mismatches (§2.4).

What is *not* open: prose-driven mutation of live configs with no lockfile, no diff, and no revertible history — hand-mutated harness configs accumulate `.bak` graveyards. The bookkeeping is carried by a capability tool: **the lockfile is `aos-cap`'s file** (capability-lifecycle) — agents call verbs, never edit the YAML. That is RFC-004's named reopen path, taken; the RFC's no-kit-level-tool decision stands.

### 5.5 Degraded modes

A missing `preferred`/`optional` host feature does not block install. Per-schedule `degraded:` policy: `manual` (register an invocable skill + a run-card the user or a heartbeat can trigger), `skip`, or `inline` (fold into an existing scheduled agent's prompt). `doctor` lists every degradation. This is how one capability serves harnesses with real schedulers and harnesses with none.

**Single-owner rule for skill and agent names (normative):** a harness keeps one flat skill namespace, so an installed name (§2.1) has **exactly one** owner — the capability that ships it. A second capability claiming the same name would silently override the first, with no error and no diff to notice. The installing agent gates every name before writing (§5.4) and stops on a collision; the fix belongs in the package (rename it upstream, or in the user's own capability), **never a local rename**, which would leave one user's harness disagreeing with everyone else's about what a skill is called.

**Agent names are the same hazard in a different directory.** Harnesses keep agents in a flat per-harness namespace too — Hermes `~/.hermes/profiles/<name>/`, Claude Code `~/.claude/agents/<name>.md` — so two capabilities shipping `archiver` override each other exactly as two skills would. An agent's installed name is therefore computed from the same declared `skill_prefix` (§2.2), gated before it is created, and single-owner on the same terms. One prefix governs both namespaces: a separate `agent_prefix` field stays out until two in-repo capabilities need divergent prefixes machine-read (rule of two, §2.2). The gate reads the household's other capabilities and the lockfile's recorded links; enumerating the agents a harness *already* has is a different command per harness (`hermes profile list`, `ls ~/.claude/agents/`, …), so where that source is not consulted the gate must **say which source it skipped** — a clean result against two of three sources is not clean.

**Single-owner rule for crons (normative):** a capability may be installed into several harnesses from one household, but each of its `cron[]` entries runs in **exactly one** harness at a time. The lockfile's `cron_owned` lists the ids the capability owns; *which* harness runs them is established by the installing agent's cross-agent introspection before it creates a job (a per-harness owner field would be a lockfile schema change — rule of two applies). Two harnesses running the same nightly drain against the same KB is a one-writer violation waiting to fire; the installing agent must ask (or reassign) when a second install would duplicate a cron, and `doctor` flags duplicates.

---

## 6. The importer

Importing is how the commons gets seeded ("wrap what you already built" — problem G, §1.3) and how the personal-trainer loop starts. It ships as the `capability-import` skill of `capability-lifecycle` (§7) — it was its own capability until the build phase showed it shared an invariant, word for word, with the build skill it hands off to (§9): read-only on the live harness, write-only into a draft it owns, never install, never open the PR.

Like everything else in the kit, **it is invoked conversationally, not by a CLI** (see the note on `aos <verb>` in §1.1) — and it is *more* agentic than install, because it is pure judgment (introspect → cluster → map → split) and it only *reads* your harness and writes a draft; it never mutates the live setup. You tell your harness agent, in plain language:

> *"import my trip-planning use-case — the skill and its agent — into the aos kit."*

The skill then drives your harness agent (which already knows its own setup, and reads the cheat-sheet's introspection section) through this pipeline:

1. **Inventory** — the harness agent, guided by its cheat-sheet's introspection section, enumerates skills, cron entries, profiles/groups, workspace files, plugins.
2. **Cluster** — the LLM groups artifacts into candidate use cases ("these two skills + this cron + this persona fragment = trip planning").
3. **Map** — each artifact to its package primitive: skill → `skills/`, cron entry → `cron[]` (prompt extracted to `prompt_ref`), agent → `agents/<agent>/AGENTS.md`, persona fragment → context block, KB conventions the use case relies on (directory structures, entry formats) → `kb/` zone templates + `kb.zones` declarations. **Inline secrets are flagged and never copied.**
4. **Split generic from personal** — the inverse of the install transform: reusable mechanism goes into the package skeleton; user nuance goes into a draft `MOD.md`. This split is the importer's hardest judgment and its core value.
5. **Emit** — `<aos_home>/personal/capabilities/<id>-draft/` + draft `MOD.md` + `GAP.md` (hardcoded paths, harness-only APIs, unmappable pieces, flagged secrets). The importer **never installs and never opens PRs itself** — output is a reviewable draft the author cleans up and submits.

Acceptance fixtures: the maintainers' existing Hermes-built trip-planning and scheduling flows; the cross-user acceptance test is the personal-trainer loop end-to-end (§1.1).

---

## 7. Reference capabilities & build order

Ten capabilities ship as v0.1's reference set (one-page specs in `capabilities/`). Order is chosen so each step exercises exactly one new seam; a step is done when the seam holds:

| # | Capability | Tags | New seam it proves |
|---|---|---|---|
| 1 | **kb** | infra | The whole neutral contract + first cheat-sheet, Hermes (registry, router, base engine: store/curation/state, `kb` tool, Archiver agent, entry skill) |
| 2 | **capability-lifecycle** | infra | The lifecycle itself as one capability: install/upgrade/remove/onboard/import/build/contribute/evolve/review materialized into the harness as ten skills, the MOD.md overlay operationalized, the lockfile and installed skill names tool-owned (`aos-cap`), cheat-sheets shipped in-capability, and the MARS mode boundary (§9) as a block on the front agent's identity file |
| 3 | **work-tracker** | usecase | First vertical composing on kb + crons; first real routing traffic; and `calendar.write` with declared degraded modes, since scheduling a commitment is what the capability is *for* |
| 4 | **session** | infra | A capability tool that reaches the harness through its recorded CLI (`aos-session open|notify`), driven by the cheat-sheet `mapping.session` row, with no harness name in its code |
| 5 | **ptt-mode** | infra | `voice.*` host vocabulary (wraps existing TTS/PTT pieces) |
| 6 | **interviewing** | infra | Capability-depends-on-capability (consumes ptt-mode optionally) |
| 7 | **news-tracker** | usecase | Nothing new — the "boring port" proving the contract is cheap to use |
| 8 | **permission-gate** | infra | Capabilities-ship-code: `adapters/*/plugins/`, hook-vs-patch, the §4.3 ACL model enforced |
| 9 | **router** | infra | Front-door persona dispatch (fixes "multiple-personality disorder"); adopt-native-router vs kit-provided per harness |
| 10 | **agent-comms** | infra | The side doors: agent→agent envelope, the glass-box rule (no dark channels), loop/budget guards |

> **Amendment (2026-07-29).** This table had ten rows. **`time-blocking` is absorbed into
> `work-tracker`** rather than deferred: finding time for a commitment is not a separate
> capability from making one — the same exchange that files "I need to write the CFP" is the
> one that should block the time, and splitting them meant the user said a thing once and got
> half an answer. `calendar.write` and its degraded modes therefore arrive at step 3, which is
> where the seam actually is.

kb and capability-lifecycle are built together: the installer needs the interview engine, which lives inside the lifecycle capability (it was a separate `onboarding` capability, and `importer` and `capability-builder` were separate too, until the build phase showed the four were carving one subject — §9 records the firm-position change and the three one-pagers are merged into `capability-lifecycle.md`). Historical note: the importer used to land as early as possible after them because its GAP reports are the fastest source of spec fixes. `capability-builder` and `capability-lifecycle` are appended rather than resequenced near the front, where they conceptually belong — see each one-pager's build-order note; both were built at the maintainer's direction, out of the original sequence.

---

## 8. Decision index

### Firm positions (argue via issues against the section)

| Decision | Position | § |
|---|---|---|
| License | MIT | header |
| Distribution | Batteries-included: one repo, curated composing set; locally registered source roots in scope (the `personal/` root; org "distributions" the named future seam); a capability named by its repo installs after a review; registries, marketplaces and discovery out of scope for v1 | §1.1, §2.2, §3.1 |
| Simplicity | The kit = **protocol (backbone) + implementations** — no runtime, no framework; "the new software is a prompt" | §1.1 |
| Shipped software | Standalone programs behind a process boundary; per-harness hooks are thin shims that call them | §2.4 |
| Capability tools | Deterministic-executor tools ship inside capabilities (entry-skill `scripts/`), never as a kit-level helper; [D]-only, never call an LLM (one exception: `aos-cap adapt`, §3.2); files+exit codes are the interface (RFC-004 resolved) | §2.4 |
| Capability anatomy | Five building blocks (skills · agents · tools · crons · patches); CAPABILITY.md = installer briefing, dead after install; entry skill named after the capability = runtime face | §2.5 |
| Skill packaging | ≤500-line SKILL.md, one-level references, assets bundled in skills (scripts executed, never loaded), trigger-rich third-person descriptions | §2.1 |
| Skill and agent identity | An id is capability-local; the *installed* name (`<skill_prefix><id>`, entry skill verbatim) is the shipped identity — computed, globally unique, single-owner per harness, gated deterministically before every install. **Agents share the same prefix and the same rule**, in their own flat namespace. Skills name actions, agents name roles | §2.1, §2.2, §2.3, §5.4, §5.5 |
| References are slots | Shipped prose never writes a computed name: it writes `{{skill: <id>}}` / `{{agent: <id>}}` and the render substitutes. A hardcoded name rots on a prefix change with no error; a bare id names nothing once installed. A dangling slot fails the render and CI; a backslash escapes an example | §2.1, §2.5 |
| Crons | `exec:` (mechanical, deterministic-only) xor `agent`+`prompt_ref` (judgment) per entry; manifest key `cron:`, expression field `expr:`, lockfile `cron_owned` | §2.2, §5.5 |
| Capability format | Agent Skills superset + minimal manifest as `CAPABILITY.md` (md + typed frontmatter — one format everywhere), rule-of-two growth | §2 |
| Layering | One package kind + tags; harness code is an adapter concern | §1.2, §2.4 |
| Overlay | `MOD.md` at mirrored paths in the `personal/` root (the household layout), markdown + typed frontmatter, inviolable invariant; renders are machine-local build output in `rendered/`, never committed | §3.1 |
| Install transform | The tool renders, links and records; the model weaves the user's prose into marked units only; the installing agent interviews, wires what is harness-native and shows the diff. The procedure is owned by the capability-lifecycle capability (skills + `aos-cap` tool); MOD.md states the user's deltas and the agent re-applies them | §3.2, §3.3, §5.1, §5.4 |
| Personalization round-trip | User edits flow back into MOD.md; overlay is the source of truth; MOD statements are promotable upstream (genericized, signal-gated per §9) and retire once upstream covers them | §3.3, §9 |
| Upgrades | Ledger re-render: uncaptured drift folded into MOD.md, fresh upstream × MOD.md re-applied into `rendered/.staging/<id>/`; review = diff of live against staged, `aos-cap swap` = accept, `aos-cap discard` = decline | §3.3, §3.4 |
| Multi-KB | Registry + rules-first routing, LLM only above confidence bar, uncertain → default inbox | §4.1–4.2 |
| KB authorization | Shared KBs never accept LLM-routed writes; ACL model shared with future permission gate | §4.3 |
| KB substrate | The kb capability IS the methodology (three-pillar base engine: store / curation / state; current-truth doctrine; `kb` tool + `.kb/base.yml`). No pluggable seam in v0.1, and the registry's lineage field is retired with the seam it was hedging; a second methodology is an RFC-level event | §4.4 |
| KB trust model | Two fields: `verified: true\|false` (agent-written pages start false; user confirmation flips) + `origin:` back-pointer; one skill rule — don't build conclusions solely on unverified pages | §4.4, design/kb-methodology.md |
| Cross-harness | Per-harness cheat-sheets (knowledge, not code) — aids never gates (generic-mapping fallback), loaded per operation, lean (harness half only), shipped in capability-lifecycle; support-matrix honesty; no portable hook fiction | §5.2 |
| Importer | First-class in v0.1; drafts only, never installs | §6 |
| Concept name | "capability" (a capability *contains* skills; "skill"/"plugin"/"recipe" are ecosystem-reserved) | §1.2 |
| Building-mode enforcement | A conversational mode-switch `main` enforces on itself via skill instructions, gated by an explicit user-approved design before anything durable is written — not a separate materialized agent/profile; no harness in scope exposes a live conversation-handoff primitive | §9 |
| `cron` as the aos term | `cron` is the one word for a timed job throughout the manifest, lockfile, and lint vocabulary; no harness says "schedule". Decided ALM-51 | §2.2, §5.5 |
| Structured cheat-sheets | Each sheet is markdown with schema-checked frontmatter (keys `harness`, `status`, `source`, `rules`, `files`, `mapping`); `mapping` carries exactly 17 rows (10 concepts + 7 host words); body keeps six sections; the Primitive-mapping and Feature-notes tables live in `mapping`. Decided ALM-51 | §5.2 |
| Session capability | `session` infra capability with `aos-session open\|notify`; reads `mapping.session` at run time; no harness name in its code; `open` suffixes title with local time; `notify` continues session A or opens a new session only on the `missing` text; any other failure exits non-zero; no fallback. Decided ALM-51 | §7 |
| Harness record | The harness `aos-session` drives is recorded once via `aos-cap harness set <runtime>` → `<aos_home>/.aos/harness.yml`; `cli` = absolute launcher path so hooks need no PATH; the lifecycle render ships every sheet (one household can serve several harnesses). Decided ALM-51 | §3.1, §5.2 |

### Open — RFCs (group decides)

| RFC | Question |
|---|---|
| [RFC-001](rfcs/RFC-001-naming.md) | Project name (replaces `aos` placeholder) |
| [RFC-002](rfcs/RFC-002-testing-quality.md) | How a capability proves it works before merge |
| [RFC-003](rfcs/RFC-003-governance.md) | Decision process, merge policy, cadence |
| [RFC-004](rfcs/RFC-004-installer.md) | **Decided 2026-07-23:** no kit-level helper tool; capabilities ship their own deterministic tools per §2.4 (kb's `kb` tool is the first instance, and capability-lifecycle's `aos-cap` the second — the rule of two that retired the kit-level helper idea for good) |
| [RFC-005](rfcs/RFC-005-overlay-persistence.md) | **Resolved 2026-07-25 (proposed, closing after dogfood):** the `personal/` repo — one private git holding the MOD files + private capabilities (§3.1); renders moved out to machine-local `rendered/` in capability-lifecycle 0.7.0 |
| [RFC-006](rfcs/RFC-006-multi-kb-routing.md) | Multi-KB routing & authorization: does §4.2–4.3 hold? (kb's contested core; decided by replay evidence) |
| [RFC-007](rfcs/RFC-007-permission-gate-vocabulary.md) | Permission-gate policy vocabulary (inventory the group's existing gates first) |
| [RFC-008](rfcs/RFC-008-agent-comms-opinionation.md) | Agent-to-agent comms: how opinionated? (normative envelope + glass-box rule vs advisory pattern) |
| [RFC-009](rfcs/RFC-009-capability-composition.md) | **Resolved 2026-12-20 (aos 0.5):** the consumer's agent lists the provider's skill as `<capability>/<skill-id>` in its `AGENTS.md` `skills:` (§2.3) — the installer links the provider's render into that agent and records it under the consumer; the provider never names its consumers; one owner per link; `provides` graph still deferred. Was: cross-capability skill dependency — can capability B's agents use capability A's skills? (work-tracker→kb is real consumer #1, and it composes through the `kb` command on PATH — never a foreign skill) |
| [RFC-010](rfcs/RFC-010-multi-user-bases.md) | Bases several humans write to: does CI ever curate and whose key pays (Q1, **open**), the review gate as a pull request (Q2), cross-base provenance and links (Q3 — two consumers now: promoted-page `origin:` and work-tracker's `project:`), subtree privacy (Q4). Four things are already decided and built: per-person ingestion, the principal as a git author, one file per record, and enforcement by routing method |

## 9. Capability-authoring mode

The mode boundary rides the harness's native plan/read-only mode where one exists (cheat-sheet Primitive mapping, `plan mode` row) and is prompt-enforced where none does; either way, the approval gate is the only exit.

The building-mode boundary from **MARS — the Mode-Aware Runtime System pattern**: a personal harness runs in two modes, *operating* (handle requests) and *building* (design and compose capabilities), and the runtime enforces the line between them rather than trusting each conversation to notice which side it's on. Personal harnesses read as chatbots, but they're runtimes — a chat message can just as easily seed a persistent, unattended artifact (a cron, a persona, a standing automation) as it can a one-off answer. Nothing about a casual conversational turn marks that moment, and agents don't reliably self-throttle on how consequential a request is — they react to what's ambiguous, not to how much a wrong assumption could cost. The `capability-build` skill makes that boundary structural instead of leaving it to in-the-moment judgment.

**Firm-position change (2026-07-25): building mode is a mode boundary, not a package boundary.** It was a separate `capability-builder` capability until the build phase showed the split was carving one subject: the authoring skills shared their invariant word for word — read-only on the live harness, write-only into a draft under `personal/capabilities/<id>/`, never install, never open the PR — and build's mechanism/nuance split is the importer's (§6) in reverse. Four packages described one flow. Counter-proposal, taken: the boundary's teeth were never the packaging. They are the push-context context block on the front agent's identity file plus the detector skill's own description — both of which survive intact as skills of `capability-lifecycle` (§7). The honest cost, recorded rather than argued away: `BOOTSTRAP.md` installs that capability for everyone, so the boundary now reaches users who only ever consume capabilities. The block carries the narrowing that keeps it tolerable — one-off tasks are unaffected, and so is changing something aos already installed, which is the overlay round-trip (§3.3), not building.

**Firm-position change (2026-12-24): the tool may ask the model once, and most rendering needs no model.** §2.4 said a capability tool never calls an LLM, and §3.2 said the transform is agentic end to end. In practice the installing agent rewrote skills that carried no personal prose, could touch any byte, and showed its rewording as change at every upgrade. Tried first: 18 one-shot runs over three real capabilities on two harnesses; every edit applied, frontmatter intact, 13–26 seconds each. Counter-proposal, taken: the call is a pure function — text in, a list of exact replacements out, no tools, no session — so the tool stays a tool: it still decides nothing and reports by exit code. The cost, recorded: the tool now depends on the harness's command line, one cheat-sheet row that can go stale; without it the agent does the work as before.

**Firm-position change (2026-12-24): a capability may come from somebody else's repo.** §1.1 kept external capabilities out of v1. Skills from other repos were already in use as briefing prose, with no pin and no declaration, and the package format needs only a name to do the same for a capability. The scope stays narrow: the user or a package names a repo; there is no registry, no search and no trust list. The cost: a review by a model is the only thing between a stranger's code and the user's machine besides the user's own yes. That is why nothing runs before the yes and why auto-accept does not apply.

**The same push-context argument admits exactly one more block, and the line is ownership.** A skill description is pull-context, consulted only when the model thinks to; a harness with a native cron tool satisfies a schedule-shaped ask the shortest way and never reads one. That is why the mode boundary must be push-context — and it applies equally to aos's own *vocabulary*: what a capability is, and that the user's things live in the household. Nothing else in a harness would ever say so. What the same argument forbids is a copy of the **user's identity facts** (timezone, working hours, sacred time): every harness in scope already owns user context, `MOD.md` is the authoritative store (§3), and a second copy is a second source of truth for facts the kit does not own — it was written once, read by nothing, and removed. Two blocks, both marker-delimited (§5.3), and the test for a third is whether anything but aos could have told the agent.

The detector watches for use-case-shaped requests — recurring, systemic, or defining new persistent behavior — as distinct from task-shaped ones, and interrupts before anything is built: *"should we plan this methodically?"* Decline, and operating mode continues uninterrupted. The gate is deliberately narrow — it fires on persistence, not on word choice — because gating everything trains a user to stop reading what they approve, which defeats the point.

Agreeing crosses into building mode, which is a **procedural mode-switch `main` enforces on itself, not a separate materialized agent or profile** — no harness in this kit's scope exposes a live mid-conversation handoff primitive, and a hard process boundary isn't required for the boundary to hold; it only needs to be consistently enforced. The procedure:

1. **Intake** — surface gaps instead of silently filling them.
2. **Research** — subagents investigate reuse, feasibility, and precedent; report only, never write.
3. **Design** — one proposal artifact, shaped like this document's own one-pager convention, that the user evaluates as a whole rather than absorbing one reply at a time.
4. **Approval** — nothing proceeds without it. The moment a durable artifact would be created is exactly the moment ceremony is cheapest to add and most expensive to skip.
5. **Build** — materializes a capability package into the user's `personal/` root (§3.1). Like the importer (§6), it never installs, and it never opens a PR unprompted — only on the user's explicit yes; the already-specified install flow (§5) picks up from there. At build completion the builder runs the generality judgment below: pass → it *offers* "want to contribute this?" (yes → duplicate the **shipped** package — §2.1 files only, never the MOD file or a render — onto a topic branch in `upstream/` cut from canonical `main`, scrub, quality gate, PR opened on confirm; that branch is the one legitimate write into the clone and stays overlay-free by construction); clearly niche → no prompt, one soft "say *contribute it* anytime" line; borderline → suggest a signal issue.

The same capability evolves capabilities that already exist: feedback is classified small (applied directly, summarized afterward — no gate) or major (re-runs the research/design/approval shape, scaled to a diff rather than a full proposal) by agent judgment against worked examples, not a fixed checklist.

**Promotion judgment (shared by the evolver's overlay exit, §3.3, and the builder's contribute offer).** Promotion is **signal-gated, never reflexive** — the default fate of every evolution is the user's MOD, silently. An offer fires only on: objectively broken; forced mechanism override (the render was edited *beyond* the `{{mod:}}` slots — lockfile drift flags *that* a render changed; establishing *beyond-slots* means comparing against a fresh render — never their value); or user-initiated. Contribution takes the **lightest sufficient rung**: +1 an existing signal issue → a new signal issue (the `promotion-signal` label is the maintainers' demand ledger) → knob/fix PR → capability PR; uncertain generality always goes issue-first, and the governing principle is **one user's need is a MOD statement; two users' need is a knob** (rule of two, applied socially). False positives are priced with the user's attention first — a nagging agent drives users out — so offers are one-liners at a conversation's natural end, at most one per conversation, once per statement ever.

**Hard invariant (normative):** the agent **never** opens a PR, files an issue, comments, +1s, pushes, forks, or creates a remote branch — for upstream or any repo the user does not own — without the user's explicit approval or request. No exceptions, regardless of judgment confidence. The framework above decides what to *offer*; only the user decides what leaves the machine, and `gh pr create` / `gh issue create` confirm once more before firing.

## Appendix A: Problems A–G → mechanism

| Problem (§1.3) | Mechanism | § |
|---|---|---|
| A. Share the horizontals | Infrastructure capabilities (kb, capability-lifecycle, session, ptt-mode…) in the shared repo | §2, §7 |
| B. Share the verticals | The capability package: Agent Skills core + manifest + onboarding + overlay slots | §2 |
| C. Cross-harness portability | Portable skill core + per-harness cheat-sheets read by the installing LLM + support-matrix honesty | §5 |
| D. Preserve personalization | The `personal/` root (MOD files + the user's own packages), inviolable invariant, round-trip | §3.1, §3.3 |
| E. Enable upgrades | `git pull` can't touch `personal/` (different repo); the overlay re-applied to fresh upstream, the live-vs-staged diff gate, `aos-cap swap` = accept | §3.4 |
| F. Harness modifications | `adapters/<harness>/plugins/` in ordinary capabilities; no third layer | §2.4 |
| G. Lower the contribution barrier | The `capability-import` skill (introspect → cluster → map → split → draft + GAP report) + the promotion funnel (overlay exit §3.3, signal-gated judgment §9, builder's contribute offer) | §6, §3.3, §9 |

## Appendix B: Risk register

| # | Risk | Falsifier / test | Fallback |
|---|---|---|---|
| 1 | **Re-render fidelity** — upgrades silently drop personal nuances or upstream fixes | Replay an upgrade of a personalized capability against a hand-made expected result; diff. Live signal: the per-file diff of the live render against the staged one a user actually reviews before `aos-cap swap` | Tighten MOD.md structure (more typed frontmatter, less prose); the OS trash holds the replaced render; worst case, constrain re-renders to marker-block regions |
| 2 | **Routing accuracy** — misroutes poison trust in multi-KB | Replay 2 weeks of real captures, hand-labeled; misroute rate must stay <5% and the review queue must drain nightly | Drop LLM routing entirely; channel-pinned KBs + explicit tags only |
| 3 | **The "primitives rhyme" bet** — the neutral declarations + cheat-sheet translation can't express real harness needs | After porting 2 capabilities to all 4 first-tier harnesses, measure per-capability `adapters/` override volume; >~35% of neutral core falsifies the bet | Invert: portable SKILL.md core + thick per-harness packages, drop the neutral middle |
| 4 | **Round-trip discipline** — user edits to rendered installs don't make it back to MOD.md, overlay rots | `aos-cap verify` artifact drift (a render file whose hash changed) trending up over weeks of live use | Route all tweaks through `capability-evolve`; `verify` makes an unfolded hand-edit visible as drift rather than silent, and upgrade folds it into `MOD.md` before re-rendering (§3.4) |
| 5 | **Spec-before-use** — contracts here that no build validates | Every § names its consuming build step (§7); a § no reference capability exercises by build 10 gets cut | Rule-of-two applies to the spec itself |
| 6b | **Skill-name collision** — two capabilities (or a capability and something the harness already had) claim one installed name; the loser is silently overridden, with no error and no diff | Deterministic gate before every install (§5.4, exit 17) across the household, the lockfile, and the harness's own skills; kit-side lint on the computed name | Names are computed from `skill_prefix` (§2.2), so a whole family renames in one field; worst case a capability is renamed upstream |
| 6 | **Duplicate crons across harnesses** — the same job installed twice violates one-writer | `doctor` duplicate-schedule check across the lockfile | Single-owner rule (§5.5); worst case, crons become explicitly harness-pinned in MOD.md |
| 7 | **File-retrieval ceiling** — structure + BM25 degrade on bases past ~10K pages | Dogfood: recall quality on the largest live base; complaints of missed hits with confirmed on-disk answers | Rebuildable derived caches in `.kb/` (gitignored, delete-and-lose-nothing) — never a store that outranks the files (§4.4) |
| 8 | **Authorization read-surface leaks** — a grant honored on the write path but not by search/list/graph surfaces | e2e probes leakage explicitly (ungranted reads via every surface), not just happy-path routing | Any surface that reads a base must consult grants; a surface that can't is documented as such in the capability README |
| 9 | **Symlink/mount fragility** — a harness doesn't follow symlinked skill dirs, or a container can't see `rendered/`, so installs silently degrade or break | Per-harness e2e: install, confirm the harness loads the linked skill, and `aos-cap verify` reports no link damage. Hermes is verified; OpenClaw/NanoClaw/Nanobot are research-drafted claims | No silent fallback: the contract bans copies (one canonical render), so a harness that cannot follow links is documented as unsupported in its cheat-sheet and support matrix until the mount/link path works. Introducing a copy mode would need a lockfile field and a `verify` mode — an RFC-level change, not an install-time improvisation |
| 10 | **Harness CLI changes** — a new harness version moves the launcher recorded in `harness.yml`, or changes a flag or a message that `mapping.session` names | `aos-session` exits non-zero with the harness's own stderr (`[CRON_FAILURE]`) and each caller's failure path records it; the live e2e re-probes the session row after a harness update | Re-run `aos-cap harness set <runtime>` for a moved launcher; edit the sheet's `mapping.session` row for a changed flag or message — no capability re-install |
