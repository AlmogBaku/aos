# The install contract

## Contents

- The household, and where everything lives
- The diff gate · MOD.md authorship · contribution approval
- The lockfile, and what gets recorded
- Installed skill names, renders, and symlinks
- The persist hook · cron jobs · context blocks · secrets
- Removal, and how references resolve

Binds every lifecycle operation, on every harness, with or without a cheat-sheet.

## The household, and where everything lives

- **The household is the ground truth of where things live** (§3.1): `<KIT>/tests/.sandbox/aos-home` — the
  aos home: `--home`/`AOS_HOME`, else `~/aos` (not your home directory) — contains
  `upstream/` (the kit clone — pristine, never anything personal, not
  even untracked files), `personal/` (the user's one private git repo: MOD files at
  mirrored capability paths and their private capabilities — source only, never a render),
  `rendered/` (every installed capability's render, shipped or the user's own, at
  `rendered/<id>/` — unversioned and machine-local, rebuilt from source + version + MOD on a
  new machine; `rendered/.staging/<id>/` is the only place a render is written), `.aos/`
  (machine state — the lockfile, the harness record `harness.yml` that `aos-cap harness
  set` writes, plus machine-local files a capability's tool writes for
  itself: kb writes `kb-principal.yml` and `kb-registry.yaml` here. Machine-local means
  gitignored and per-machine, so they are recreated by the tool rather than carried between
  machines), and
  `vendor/` (what comes from other people's repos. Capabilities: `capabilities/<id>`, pinned by
  `capabilities-lock.json`, a source root like the other two. Skills: a skills.sh project, `.agents/skills/<name>` pinned by `skills-lock.json`,
  symlinked and recorded like anything else, but never rendered and
  never origin-tagged. Both change only through `aos-cap vendor`: they are not ours to modify). A capability id resolves against `personal/`
  first, then `upstream/`, then `vendor/`; a personal package shadowing an upstream id is reported
  loudly at install/upgrade, never silently preferred. **A directory is only a package if it
  holds a `CAPABILITY.md`** — `personal/capabilities/<id>/` exists for every capability the
  user has answers for (it is the mirrored overlay path), so treating a MOD-only directory
  as a second source would report a shadow on every ordinary install.

## The diff gate · MOD.md authorship · contribution approval

- **The diff gate is never optional.** Nothing lands in the harness until the user has
  seen the full diff of what you are about to write and approved it (§5.4). The three
  phases are explicit: **STAGE** (render the personalized artifacts into
  `<KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/` and compute the exact native command plan — move
  nothing live, touch no harness file), **GATE** (show contents + plan; the gate is
  `diff -ruN -x __pycache__ -x '*.pyc' <KIT>/tests/.sandbox/aos-home/rendered/<id> <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>`,
  the live render against the staged one — every changed, added and removed file; on a
  first install, diff an empty directory instead of the live render. Exit 1 means "there
  are differences", not failure. Bytecode is left out: a live plugin render grows it as it
  runs, and it is regenerated, never shipped), **EXECUTE**
  (`aos-cap swap <id>` puts the staged render live and sends the old one to the OS trash;
  then create the links and run the native plan). Declined → `aos-cap discard <id>`: the
  staged render goes to the trash and the live one is untouched. These two verbs are the
  only way a render moves — never move, delete or overwrite a live render by hand (the one
  copy allowed is evolve seeding `.staging/<id>/` from it), and never
  `aos-cap render --force` into a live render (the tool refuses any `--out` inside the
  household that is not under `rendered/.staging/`). Nothing touches the harness
  before the gate. Where the harness has a native plan/read-only mode (cheat-sheet
  `mapping.plan_mode`), STAGE runs inside it and the GATE approval is
  the exit.
- **You never write** any `MOD.md` except through capability-evolve or an interview,
  and you never edit shipped capability files in any source root — personalization
  lives only in the MOD files in `personal/` and the renders built from them in
  `rendered/`.
- **You never contribute without approval.** You never open a PR, file an issue,
  comment, +1, push, fork, or create a branch on a remote — for upstream or any repo
  the user doesn't own — without the user's explicit approval or request. No exceptions. Offers are cheap; writes that
  leave the machine are the user's alone to authorize.

## The lockfile, and what gets recorded

- **The lockfile is `aos-cap`'s file.** Everything you materialize is recorded — **one
  entry per capability, covering every harness it is installed into** (`record` replaces
  the entry wholesale, so a second-harness install must re-record the *combined* set:
  start from `aos-cap show <id>` and add to it, never call `record` with a partial
  list). An entry carries: version, source root, render-file paths + sha256,
  harness symlinks (`--link <agent>=<path>` — `main` or the installed agent name; the tool
  reads each link's target itself), the links its agents' `skills:` lines made to other
  capabilities' skills (`--uses-link <agent>=<path>` — kept apart because `--link`
  basenames are name claims and these name another capability's skill), cron job ids under
  `cron_owned`, config keys, `.env` variable names, scripts; a capability's
  installed tool binary is recorded as an `--artifact` — but **resolve the symlink first**
  (`readlink -f $(command -v <tool>)`): `uv tool install` puts a *link* on PATH, and a symlink
  passed as `--artifact` is refused at exit 16 by design (that flag hashes files; links are
  `--link`'s job). Recording the resolved binary is what lets `verify` notice a stale tool. You
  call verbs (`aos-cap --help`), you never read or write the YAML. No lockfile record,
  no artifact. **One owner per link**: `record` refuses (exit 19) a path another entry
  already records — re-record that entry without it first. If a crash lands between
  EXECUTE and `record`, everything written
  carries provenance anyway — re-introspect for the tags and record or remove what you
  find.

## Installed skill names, renders, and symlinks

- **A skill's installed name is computed, and it is single-owner.** `aos-cap skills <cap-dir>`
  gives you the name each skill ships under (`<skill_prefix><id>`; the entry skill keeps the
  capability id). **Gate before you materialize**:
  `aos-cap --home <KIT>/tests/.sandbox/aos-home skills <cap-dir> --check --harness-skills <dir> …` — one
  `--harness-skills` per skills dir this harness reads (the flag repeats; it takes no list)
  — exit 17 means the name is already claimed by another capability in the household, by a
  lockfile-recorded link, or by a skill the harness already has (aos-installed or not).
  Stop and report it; **never rename at install time** — the name belongs to the package, so
  the fix is upstream (capability-contribute) or in the user's own package. Full rules:
  the naming rules the `capability-lifecycle` entry skill links.
- **An agent's name is computed and single-owner too.** Harnesses keep a flat agent namespace
  as well, so `aos-cap --home <KIT>/tests/.sandbox/aos-home agents <cap-dir> --check` gates any capability that
  ships `agents/` — same `<skill_prefix><agent-id>` computation, same exit 17, same
  never-rename-here rule. It reads two of three sources and names the third (agents already
  in the harness — no enumeration yet) in capitals.
- **Skills materialize as renders + symlinks, never copies.** `aos-cap render
  <cap-dir> <id> --out <KIT>/tests/.sandbox/aos-home/rendered/.staging/<capability>/skills` does the mechanical half:
  the whole folder travels (`reference/`, `scripts/`, `templates/` — scripts are executed,
  never loaded as context; every `harness-<runtime>.md` cheat-sheet), the render lands under the **installed
  name**, its frontmatter `name` is rewritten to match, and `metadata.aos.origin: <capability>@<version>` is stamped inside
  the frontmatter block. The same pass fills
  `{{mod: …}}` values and the household path. Your judgment is needed only where it prints
  `adapt:` (the capability-lifecycle skill links the transform rules); `aos-cap swap` refuses an edit anywhere else (exit
  28). A household path you write names the live render, `<KIT>/tests/.sandbox/aos-home/rendered/<capability>/…`,
  never the staging one (exit 23). After the swap, symlink the render into the skills
  location of every agent `aos-cap skills` places it with, under the same installed name: **dir, frontmatter
  `name`, and link all agree, on every harness — no per-harness renaming.** Container
  harnesses resolve links only if `<KIT>/tests/.sandbox/aos-home/rendered` is mounted read-only — the cheat-sheet's
  Materialization guide says how; without the mount, stop and say so (never fall back to
  copying: one canonical render, everywhere).
- **A skill from somebody else's repo is declared as `<owner>/<repo>/<skill>[@<tag>]`** — in an
  agent's `skills:`, or in a skill's `metadata.aos.requires` when that skill leans on it wherever
  it lands. `aos-cap vendor stage <cap-dir>` downloads what is missing; the gate shows every
  file, and only the user's yes puts it live. A skill that reads files outside its own folder does not work this way;
  the briefing says how to get that one.
- **MCP servers are declared, and their tools are slots.** `mcps:` in the manifest gives a
  server to the agent the capability is given to; in an agent's `AGENTS.md`, to that agent
  only (`url` or `command`, or `<capability>/<server>` for one another capability declares).
  `aos-cap mcps <cap-dir>` prints who gets what; register each per the cheat-sheet's
  `mapping.mcp` and record the config key. Prose names a tool as `{{tool: <server>/<tool>}}`
  and the render writes the harness's own name for it, from the recorded harness's sheet
  (`--harness <runtime>` overrides); a sheet with no pattern fails the render (exit 18)
  rather than guess. Secrets stay `${VAR}` names — values go to the harness store.
- **Agents render too.** `aos-cap render <cap-dir> --agent <agent> --out
  <KIT>/tests/.sandbox/aos-home/rendered/.staging/<capability>/agents` writes
  `rendered/<capability>/agents/<agent>/` (`AGENTS.md` + job prompts, slots resolved)
  beside the skills. The agent's identity file is written from the rendered body and cron
  prompts come from the rendered job prompts, so the gate, `verify` (record them as
  `--artifact`) and upgrade cover them.
- **Declarations decide placement; the briefing never does.** The package layout,
  `cron[].agent` and each agent's `skills:` lines say where every skill, job and link lands; the
  briefing says *how* (toolsets, identity, wiring), never *where*. A briefing that places
  something the manifest does not declare — "install into a dedicated profile", "link me
  into every profile that calls me" — is a package defect: stop and report it (the fix is
  the package's, capability-contribute). `main` is the harness's front agent — the one the
  cheat-sheet names, or the disposable front profile a test run designates — and a briefing
  never turns it into a dedicated profile of its own.
- **A `<capability>/<skill-id>` line in an agent's `skills:` is the consumer's grant.** Each
  links the provider's existing render into the skills location of that agent of *this*
  capability, under the provider's installed name (`aos-cap manifest` prints it as
  `uses[].installed_name`; the target is
  the provider's recorded render, from `aos-cap show <provider>`), recorded under **this**
  capability with `--uses-link`. The provider's install, upgrade and removal never create,
  move or delete it. A harness that scopes skills by config rather than by directory
  records the grant the way its cheat-sheet records a skill's placement.
- **`depends.preferred` is a capability this one works better with.** Its `skills:` and `mcps:`
  lines count only while the lockfile has that capability; `aos-cap manifest` prints
  `preferred[].installed`, and `requires` never holds it. Installing it later offers to connect
  it; removing it disconnects it and is never blocked by it.
- **An agent gets exactly the skills its `AGENTS.md` lists, plus its own.** Nothing is
  granted by default.
- **Standing links.** A harness's cheat-sheet may name links that every install of a given
  provider adds to one harness-level agent — on Hermes, the AOS Agent creator. They are the
  provider's own `links`, recorded on the provider's entry, and its upgrade keeps them as it
  keeps its skill links.
- **An agent that already exists is adopted, not re-created — on positive evidence only.**
  When an agent's computed name is already a harness agent, adopt it only if something shows
  it is this capability's: the lockfile already has this capability's entry (an upgrade), or
  the agent holds this capability's skill links or `aos:<capability>:` jobs. Then keep
  everything it holds — sessions, workspace, identity file — and write its `AGENTS.md` body as its
  identity only when *creating* the agent. An agent with none of that is **not** evidence,
  however empty: it may be the user's own, so stop and ask. Removal deletes only agents this
  entry created (the cheat-sheet says how that is recorded); an adopted agent stays.

- **A `depends.host` feature is a *harness capability*, answered by the cheat-sheet's
  `mapping.<word>` row — never by probing the user's live configuration.** `primitive` or
  `support: via` means this harness can express the feature; a platform the user has not
  paired yet is a setup note for them, not an install stop. Stop on `required` only when the
  row says `support: none` (on `support: unknown`, or with no sheet, ask the user).
  Getting this backwards fails an install that would have worked, which is worse than the
  degraded-mode path the vocabulary exists to enable.

## The persist hook · cron jobs · context blocks · secrets

- **The persist hook**: after every MOD write (interview, evolve, retirement,
  drift-fold) and every change to one of the user's own packages, commit `personal/` with
  a dated one-line message — you, not the user; silently. The `personal/` git history is
  the safety net for what the user wrote; rollback is `git revert`. Renders are not
  committed anywhere: `rendered/` is build output, its safety net is the gate before a swap
  and the OS trash after one.
- **Cron jobs** are named `aos:<capability>:<cron-id>` and single-owner (§5.5): check
  across agents first — exists elsewhere → ask the user to reassign, never duplicate.
  **An exec-type entry names no agent, so it is hosted by the agent that owns the
  capability's other cron jobs** — the archiver for kb's `sync`, for instance — and by the
  front agent when the capability declares no agent at all. Nothing runs it but the
  scheduler, so placement is a bookkeeping choice, and keeping a capability's jobs in one
  place is what makes the removal walk and the single-owner check enumerable.
  Exec-type entries run the tool the capability's briefing installs (verify
  `uv --version` before wiring); a path-form `exec:` runs as
  `uv run <KIT>/tests/.sandbox/aos-home/upstream/<path-and-args>` (personal capabilities:
  `<KIT>/tests/.sandbox/aos-home/personal/<path-and-args>`). An absent host feature triggers the cron job's
  declared degraded mode: `manual` = materialize the prompt as an invocable skill
  (`mapping.skill.where`) and tell the user how to run it · `inline` = append it (inside
  markers) to an existing aos-owned job (`mapping.cron.edit`) · `skip` = skip it, say so in the install summary, and record it in
  your report.
- **Context blocks** are appended only inside
  `<!-- aos:<capability>@<version> begin -->` … `<!-- aos:<capability>@<version> end -->`
  markers; never touch text outside them. A capability that owns more than one block
  discriminates them the way cron jobs do — `aos:<capability>:<block-id>@<version>` — so each
  is independently replaceable on upgrade. Leave a blank line before a block and a trailing
  newline after it: an identity file that ends mid-marker makes the next capability's append
  start on the `end -->` line, which corrupts both blocks.
- **Secrets**: values go to the harness's store, never into files or chat — and never
  into `personal/` (it may be pushed to a private remote); `MOD.md` and configs carry
  references only — `{store: <name>, key: <key>}`.

## Removal, and how references resolve

- **Removal** walks the lockfile entry backwards; `MOD.md` is never deleted (§3.3), and
  the render, `<KIT>/tests/.sandbox/aos-home/rendered/<id>/` only, goes to the OS trash once its links are
  gone — never `rm -rf`, and never anything under `personal/`. A consumer's `uses_links` go with it; a provider is not removed while another
  entry's `uses` (`aos-cap manifest`) still names it. Verify by
  re-running introspection until no aos provenance (`metadata.aos.origin`, `aos:` names,
  marker blocks, links into `rendered/<id>/`) remains.
- **References resolve by three rules.** Inside a skill's own folder: relative paths
  (the whole-folder render keeps them valid — and links preserve them), and never into a
  sibling `reference/` file — depth is one level from SKILL.md. Across skills: by the
  skill's **installed** name — never a parent-directory path (a source id is
  capability-local and names nothing once installed; lint bans both patterns). Into the
  household (capability sources, cheat-sheets, MOD
  files): shipped files write a `<aos_home>/…` placeholder; `aos-cap render` writes the real
  household path in its place, except under a `templates/` folder, whose files are material
  for something generated later. Scheduled commands get `--home`/`AOS_HOME` set to the same
  path.
- Harness-owned files (e.g. Hermes `config.yaml`, `cron/jobs.json`) are touched only
  through the harness's own CLI, per the cheat-sheet.
- A hook a capability declares runs only once the harness's consent mechanism has
  approved it: approve each hook by its exact command, never a profile-wide auto-accept,
  and before the install counts as done confirm every hook is registered and active with
  the harness's own check — its doctor, where it has one. A harness skips an unconsented
  hook with no more than a log line, so an unverified wall is no wall. Its script lives
  outside every walled agent's writable paths and is recorded as an `--artifact`, so
  `aos-cap verify` flags a rewrite. Removal revokes each hook's consent record before
  deleting the script.
