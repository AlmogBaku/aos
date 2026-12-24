# Design deep-dive: installation, end to end

*Companion to ARCHITECTURE §3 + §5. Every flow the installer story implies: bootstrap, dependency-ordered install, upgrade, removal — with the deterministic/agentic boundary marked on every step: **[D]** = mechanical (checkable, scriptable — `aos-cap` carries the bookkeeping verbs; RFC-004's reopen path, taken), **[A]** = LLM judgment.*

## 1. Bootstrap: the first five minutes

There is no installer binary to download. The kit's README opens with a paste-block (the gstack lesson — paste-to-install is the whole funnel — minus their Bun/bash dependency):

> Paste into your agent: *"Fork and clone https://github.com/AlmogBaku/aos.git to ~/aos/upstream (a plain clone works too), read ~/aos/upstream/BOOTSTRAP.md, then set me up."*

One file, on purpose: `BOOTSTRAP.md` is a warm stub — it defines the install *experience* (welcome and explain first; tone contract in the capability-lifecycle entry skill's Experience section) and hands the machinery to the capability-lifecycle capability, whose skills carry the contract and load the cheat-sheet (`capabilities/capability-lifecycle/skills/capability-lifecycle/reference/harness-<harness-runtime>.md`, §5.2) — the human never has to name their harness.

Bootstrap sequence the agent then follows (from `BOOTSTRAP.md`, at the clone root beside the README — the human's door and the agent's door side by side):

0. The paste-block already cloned (a plain clone — `origin` = canonical; silent, harmless). **Not a fork**: §5.4 lists `fork` among the writes requiring the user's explicit approval, so the paste-block cannot ask the agent to perform one. Forking later is one command (`gh repo fork --remote`), and the agent offers it at most once. **Welcome first** — what the kit is, what will happen, questions answered — before any other action; then **[D]** prerequisites: `git` and `uv` (required — `uv` carries the bookkeeping tool; offer the official installer, refuse to continue without).
1. **[D]** Verify the clone shape; **create the household**: `personal/` git-init (offer a private remote — `gh repo create --private`; forks are public, nothing personal ever lands in the clone), seed the mirrored shape; then inline-install the **capability-lifecycle** capability (the only chicken-and-egg break): read its contract reference in full, `uv tool install … aos-cap`, `aos-cap --home ~/aos init`, render its five skills into `personal/` and symlink them to the front agent per its cheat-sheet (none for this harness → its no-cheat-sheet reference: generic mapping contract, self-drafted sheet, diff-gated — never a stop), STAGE→GATE→EXECUTE, `aos-cap record`.
2. Hand over to the installed skills: run the **global interview** (`capability-onboard`, whose own `ONBOARDING.md` is the global one → `personal/MOD.md`) then install **kb** through `capability-install` (its interview + KB adopt/init → `.aos/kb-registry.yaml`) as ordinary §2 installs.
3. Done — celebratory specific summary. Everything after is `install <capability>` on demand, triggering the materialized skills.

## 2. Installing a capability

```mermaid
sequenceDiagram
    actor U as User
    participant H as Harness LLM (installer role)
    participant O as Onboarding capability
    participant L as .aos/ lockfile
    participant HA as Harness artifacts

    U->>H: "install personal-trainer"
    H->>H: [D] read CAPABILITY.md
    H->>L: [D] dependency check: kb? capability-lifecycle? installed — versions = repo revision
    Note over H: missing dep → recurse: install it first (its interview included)
    H->>H: [D] host-feature check vs cheat-sheet feature notes<br/>(required missing → stop, preferred missing → note degraded mode,<br/>no sheet → check depends.host by live introspection)
    H->>L: [D] name gate: aos-cap skills --check (household · lockfile links · the harness's own skills)<br/>collision → stop, nothing written — the fix belongs in the package
    H->>O: run interview (ONBOARDING.md — questions + script)
    O->>U: [A] conversational interview (goals, gym days, injuries…)
    O->>O: [D] validate answers against ONBOARDING.md questions
    O-->>HA: [D] secret values → harness-native store
    O->>H: [A] MOD.md written (frontmatter answers + prose nuances)
    H->>H: [D] aos-cap render per unit → names, values, household path, origin tag
    H->>H: [A] aos-cap adapt: weave MOD.md prose into the units marked adapt, one contained call each
    H->>H: [A] translate declarations per cheat-sheet<br/>(agent→profile, schedule→jobs.json, skills placed per agent)
    H->>U: [D] present full diff of everything about to be written
    U->>H: approve
    H->>HA: [D] aos-cap swap puts the staged render live · aos-cap link makes the symlinks · write native injections, origin-tagged
    H->>HA: [A] register KB zones (append grant rows to target KB's AGENTS.md table)
    H->>L: [D] aos-cap record — artifacts + hashes + cron_owned (single-owner rule)
    H->>U: installed — degraded modes listed if any
```

Rules the diagram compresses:

- **Dependencies install first, recursively**, each with its own interview. No version solving exists: one household holds one version of each capability (§2.2).
- **From another repo**: staged in `vendor/.staging/`, read in full, approved, then installed like any other (§2.2). Nothing in it runs before the yes.
- **Already installed** = present in lockfile at current version → skip; at older version → this is an upgrade, go to §3.
- **The diff gate is not optional.** No artifact lands without the user seeing the diff. (Degenerate case: user says "always accept" in global MOD.md — their right, recorded there.)
- **Second-harness install** of the same capability re-runs only the transform + materialize steps (interview answers already in MOD.md), and takes **no schedules** unless the user reassigns them (single-owner rule, §5.5).

## 3. Upgrade

The riskiest operation, so every agentic step (the re-render) is fenced by deterministic gates — drift folded into MOD.md before, the diff of the live render against the staged one after (`aos-cap swap` = accept, the replaced render to the OS trash; `aos-cap discard` = decline). MOD.md *states the user's deltas* and the agent re-applies them (§3.3/§3.4): the current install is a drift source, never a merge input. Kit-wide (`update` after a `git pull` in `upstream/`) and per-capability are one procedure at two scopes:

```mermaid
flowchart TB
    A["git pull in upstream/<br/>[D] cannot touch personal/, by construction"] --> B{"capability files<br/>changed? [D]"}
    B -->|no| Z(["nothing to do"])
    B -->|yes| V["aos-cap verify: hand-edit drift?<br/>[D] → fold into MOD.md first [A] (§3.3)<br/>beyond-slots fold → §9 promotion judgment"]
    V --> M(("re-render: fresh upstream ×<br/>MOD.md → rendered/.staging/<br/>[A] — the risky step (risk #1)"))
    M --> D["diff: live render vs staged<br/>[D gate]"]
    D --> Q{"user approves?<br/>[H]"}
    Q -->|yes| W["aos-cap swap · re-hash · update lockfile<br/>· offer statement retirement [D]"]
    Q -->|no| K(["aos-cap discard —<br/>live render untouched"])

    style M fill:#FCE9EF,stroke:#A61E4D
    style D fill:#E8F5E9,stroke:#1B5E20
    style W fill:#E8F5E9,stroke:#1B5E20
```

Two honesty notes: CI requires a `version:` bump when a capability's files change (or the lockfile compares file hashes, not versions — belt and braces); and the re-render is the least-trustworthy [A] step in the system, which is exactly why it is fenced by the drift-fold before and the diff gate after. Long skills split their depth into `reference/*.md` files one level from SKILL.md (gstack lesson, aligned with the §2.1 packaging law) so re-renders diff per-file, not per-monolith.

## 4. Removal

```
read lockfile artifacts for <capability> on this harness  [D]
un-write each (cheat-sheet Removal section;               [A] (shared files need surgery, e.g. jobs.json entry)
  no sheet → reverse origin-tagged writes)
revoke KB zone grants (remove rows it added)              [D]
MOD.md is NOT deleted                                     — nuances survive reinstall; delete is the user's explicit choice
doctor verifies nothing orphaned                          [D]
```

## 5. The deterministic/agentic boundary, summarized

| Step | D/A | Backstop |
|---|---|---|
| Manifest/schema/dep/feature checks | D | CI lints the same things upstream |
| Interview | A | schema validation [D] on every answer |
| Values and names in the render | D | an unknown slot fails the render |
| Weaving the user's prose; cheat-sheet translation | A | only marked bodies (`swap` checks) · diff gate [D] · origin tags |
| Reading what another repo ships | A | pinned commit [D], the tool's list of what acts [D], the user's yes [H] |
| Writing artifacts | D | hashes into lockfile |
| Zone grant registration | A (edits a live KB file) | append-only + lint audits the table |
| Upgrade re-render (overlay re-apply) | A | drift-fold before, live-vs-staged diff gate after (`swap` = accept, `discard` = decline), reference/-file granularity |
| Drift detection, duplicate schedules | D | `doctor` |

The pattern is deliberate: **every [A] step is sandwiched between [D] checks.** The LLM is trusted with judgment, never with bookkeeping — the [D] bookkeeping column is enforced by `aos-cap` (capability-lifecycle), the outcome of RFC-004's reopen path.
