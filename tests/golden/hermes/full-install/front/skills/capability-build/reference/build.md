# Stage 4 — Build

## Contents

- Build: the package, the name gate, review and lint, the contribute question
- Acceptance
- Hand back

Only after Design is approved. Materialize into
`<KIT>/tests/.sandbox/aos-home/personal/capabilities/<id>/` — the user's private repo, where their
capabilities live until (and unless) they graduate — following the package layout
every shipped capability uses: `CAPABILITY.md`, `README.md`, `skills/<id>/SKILL.md`
(the entry skill) plus any further `skills/`, `agents/*/AGENTS.md` for every agent
Design named, `ONBOARDING.md` + `MOD.example.md` only as a pair, `kb/` only if it
touches a KB. The persist hook commits it (dated message). Each agent's `AGENTS.md`
carries the skill lines the approved design gave it (Stage 3).

**Every agent is declared, never described.** A piece with its own chat, identity or
toolset is an agent: write its `agents/<id>/AGENTS.md` (`workspace: own`), put its private
skills under `agents/<id>/skills/`, name it in its cron jobs' `agent`, and add a
`<capability>/<skill>` line to its `skills:` for each other capability's skill it loads.
"Install into a dedicated profile" in a draft briefing means this file is missing — the
installer places only what the package declares.

**Split mechanism from nuance — same discipline as capability-import, in reverse.**
Everything personal Intake captured (names, channels, hours, preferences) goes into
the package's `ONBOARDING.md` as *questions*, and into the user's own
`personal/capabilities/<id>/MOD.md` as their answers (overlay family — theirs, never
shipped, never in a PR). Shippable files get the generic mechanism plus `{{mod: …}}`
slots where nuance fills in — an answer a skill acts on reaches it only through its slot; `MOD.example.md` gets invented placeholder answers, zero
personal data. No real name, channel id, or personal detail may land in any file the
package would ship.

**Never installs for real, never opens a PR** — same invariant as capability-import. The
output is a capability package sitting in `personal/`; installing it into the harness is
the already-specified install flow, a separate step. The one install this flow runs is
Acceptance's, on a throwaway agent, removed when it ends.

Follow `capability-lifecycle`'s `reference/naming.md` for both halves of authoring: name
every skill action-oriented and bare (the prefix is applied at install), and place
knowledge where it will still resolve once installed — only the skill's own folder travels,
so depth goes in its `reference/`, another skill's knowledge is reached by naming that
skill, and anything in the household is written from a root. Run the uniqueness gate as soon
as the package is structurally parseable — `CAPABILITY.md`, `README.md`, every declared
skill's `SKILL.md` and every cron job's `prompt_ref` exist — and before rendering or
materializing anything: `aos-cap --home <KIT>/tests/.sandbox/aos-home skills <package-dir> --check
--harness-skills <dir> …` (one flag per skills dir). The verb validates the manifest first, and
the validator refuses a declaration whose README, skill folders or prompt refs are missing,
so a gate right after `CAPABILITY.md` alone cannot run. Exit 17 means the name is taken;
rename in the package, never at install time. References to other skills or agents are written as slots
(`{{skill: <id>}}`, `{{agent: <id>}}`), never as computed names — the forms and the escape are
in the same file.
For the skill's own craft — drafting, description triggering, evals — use the
`skill-creator` skill if it is installed; the aos rules above still win on names.

Before calling it done: run the **capability-review skill** over what you built. The linter
below validates schema — frontmatter, reference depth — and structurally cannot
check whether the prose you wrote describes a tool that behaves that way, or whether the flow
holds together. That gap is where most of this kit's recorded defects have lived. Review is
read-only, so it costs you nothing but the reading.

Then run the kit linter **against the personal root** —
`uv run --project <KIT>/tests/.sandbox/aos-home/upstream/tools/aos_lint python -m aos_lint.cli --root <KIT>/tests/.sandbox/aos-home/personal` (without
`--root` it lints the kit and reports green on a package it never opened) — the new
package must add zero errors, and every warning it adds is resolved or justified in its
briefing — and show the
user the full file tree plus a one-line summary of each new file.

**Then, once Acceptance (below) has run or been declined, the contribute question —
judgment-gated, never reflexive.** Run the
generality judgment (capability-lifecycle's overlay reference, "Promote and retire":
stranger test, dependency test, coherence test, the maintenance-willingness question,
the ledger search):

- **Clearly generally useful** → ask, once: *"Want to contribute this?"* Yes →
  duplicate the package onto a branch in `<KIT>/tests/.sandbox/aos-home/upstream`, run the self-containment
  scrub again on the copy, and continue per the capability-contribute skill's
  contribute reference — the PR opens only on the user's explicit confirm.
- **Clearly niche** (their org's CRM, their home server) → no prompt; one soft line:
  *"kept in personal/ — say 'contribute it' anytime."*
- **Borderline** → suggest a `promotion-signal` issue instead ("would others want
  X?") — filed only on explicit yes.

## Acceptance

A package that lints and reviews clean has still never run. Before the contribute question
and the hand back, offer to run it — it creates an agent in the harness, so it waits for a
yes; declined, or a harness that cannot create an agent or run one prompt unattended
(cheat-sheet `mapping.agent`, `mapping.cron`) → say acceptance was not run, and carry on.

1. **Throwaway agent, scratch household.** Create a new agent named `aos-test-<id>` per the
   cheat-sheet — never one that exists, and give it only a model and the tools the design
   lists. Make an empty temp directory the aos home for this stage (`--home` on every
   `aos-cap` call, `AOS_HOME` in the throwaway agent's environment) with `upstream` and
   `personal` linked to the real ones: the draft and the user's answers are read from
   where they are, and the real lockfile, renders and agents are never touched.
   `uv tool` is machine-wide, so also set `UV_TOOL_DIR=<temp>/uv/tools` and
   `UV_TOOL_BIN_DIR=<temp>/uv/bin`, with `<temp>/uv/bin` first on `PATH`, for every command
   of this stage and in the throwaway agent's environment. Without them step 2 replaces the
   user's own `kb` or `aos-cap`, and step 5 uninstalls it.
2. **Install the draft there** through the capability-install flow, the throwaway agent
   standing in for `main`; dependencies install into the scratch household the same way.
   Agents the package ships are created as `aos-test-<agent>`, and every cron job is
   created paused — it runs only when step 3 fires it.
3. **Run it.** Send each acceptance prompt from the approved design to the throwaway agent
   as one unattended turn, and fire each cron job once with the harness's own run-now
   command.
   Anything that would message a person or write outside the scratch household is named to
   the user before it runs.
4. **Show the user** each real output beside what the design said counts as right. Wrong →
   fix the package source, re-render, run that case again; a third failed round on one
   case goes back to Design, not to a fourth patch.
5. **Remove everything**: the capability-remove flow against the scratch household, then
   the `aos-test-*` agents, their cron jobs, and the temp directory. List what the
   harness still holds under `aos-test-` — it must be nothing.

## Hand back

Last — after the contribute question, and after the capability-install flow if the user
ran it here. One line on what was built, then the way back to what the user was doing when
the detector fired. Branched session: the exact command back to the original session, and
what that session must reload to see the new skills, agents or context blocks — both from
the cheat-sheet's `mapping.session` (`branch`). In place: restate the interrupted work in their
words and offer to pick it up; add the reload note if something landed in the harness.
