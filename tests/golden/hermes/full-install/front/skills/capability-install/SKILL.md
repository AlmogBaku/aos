---
name: capability-install
description: 'Installs an aos capability into this harness: reads its briefing, gates
  the skill names it would claim, renders it against the user''s MOD.md, and materializes
  agents, symlinks, cron jobs and context blocks behind a diff gate. Use when the
  user says "install" or "set up" and names a capability, offers a capability directory
  or CAPABILITY.md to install, or when another install needs a missing dependency
  installed first. Do NOT use to re-render an already-installed capability against
  fresher upstream — that is capability-upgrade — and not to change how an installed
  one behaves, which is capability-evolve. The interview it runs mid-install belongs
  to capability-onboard.'
metadata:
  aos:
    origin: capability-lifecycle@0.16.0
---
# capability-install

Not in context yet? Load the `capability-lifecycle` skill first — the map, the contract,
the overlay doctrine, and the Experience rules. Then:

1. Resolve the capability dir across the household — `personal/capabilities/<id>`
   first, then `upstream/capabilities/<id>`, counting a directory as a source **only if it
   holds a `CAPABILITY.md`** (a MOD-only directory is the user's overlay at its mirrored
   path, not a package); both are real packages → say so loudly and stop
   until the user keeps one: the tool always takes `personal/`. Then `aos-cap manifest <dir>` → validated JSON. Validation
   failure → show the tool's error, offer fix-or-report; never improvise a parse.
   Then hold the briefing to the declarations: it may say *how* to wire things, never
   *where* — a briefing that places something the manifest does not declare ("a dedicated
   profile", "every profile that calls me") → stop and report a package defect (contract).
   Named as `<owner>/<repo>/<capability>` → the `capability-lifecycle` skill's
   `reference/outside.md` first: it is downloaded, read and approved before anything here.
2. `aos-cap show <id>`: installed at this version → say so, stop — unless the user said
   "install <capability> on <agent>" and `aos-cap show <id> --agent <target>` lists no links
   yet (then step 8 stages links only); older → hand to capability-upgrade.
3. Dependencies: each capability in the manifest JSON's `requires` missing from `aos-cap list` →
   announce briefly ("work-tracker needs kb — setting that up first"), install it first,
   its interview included. A short id resolves to the installed capability; otherwise to the
   referencing package's own repo root, then `personal/`, `upstream/`, `vendor/`. One "not
   downloaded" → `aos-cap vendor stage <dir>`, read and approved the same way (step 1). `requires` covers `depends` and
   every capability an agent's `skills:` or `mcps:` line names; `uses[].installed_name`
   gives its skill's name. `vendored` rows are skills from other people's repos:
   `aos-cap vendor stage <dir>` downloads what is missing (exit 30, offline or no Node → say so
   and go on without it).
   `preferred` rows are capabilities this one works better with. `installed: true` → its skill and
   MCP lines are in `uses` and `mcps`; follow its briefing for each agent that gets its server.
   `false` → never a stop and never installed unasked: its lines are left out, and the summary
   names it with what it would add.
4. Your harness is the program hosting you. When `aos-cap --home <KIT>/tests/.sandbox/aos-home harness show`
   exits 20 (none recorded), record it: `aos-cap --home <KIT>/tests/.sandbox/aos-home harness set <harness-runtime>`;
   a household that records another harness keeps it (the one `aos-session` drives). Load your
   harness's cheat-sheet **now** — it travels with the `capability-lifecycle`
   skill as `reference/harness-<harness-runtime>.md` (load that skill, then read the file).
   The `depends.host` rows (`mapping.<word>`) first, read as what the *harness* can express,
   not as what the user has wired today (contract): a `required` feature at `support: none`
   → friendly stop with the reason; a supported-but-unconfigured channel → install, and say
   what they still need to set up; `preferred` unsupported → note each cron job's declared
   degraded mode for recording.
5. **Name gate**, before anything is written:
   `aos-cap --home <KIT>/tests/.sandbox/aos-home skills <dir> --check --harness-skills <dir> …` — one
   `--harness-skills` per skills dir this harness reads, per the cheat-sheet's
   `mapping.skill`. Read its `checked:` lines —
   a source it could not reach is named in capitals, and "clean" against two of three
   sources is not clean. Exit 17 → stop and report which name is
   taken and by whom; a collision is fixed in the package (capability-contribute, or the
   user's own source), never by renaming here. Clean → the printed installed names are
   what every later step uses (the `capability-lifecycle` skill's `reference/naming.md`).
   In the same breath, if the capability ships `agents/`:
   `aos-cap --home <KIT>/tests/.sandbox/aos-home agents <dir> --check` — agents land in a flat per-harness
   namespace too, so the same exit 17 and the same rule (fix the package, never rename
   here). It checks two of three sources; the third — agents already in the harness — has
   no enumeration yet and says so in capitals, so glance at what the harness already has.
6. Interview, iff the capability ships ONBOARDING.md — run it per the
   `capability-lifecycle` skill's `reference/overlay.md` (batched, typed validation, secrets → store per the
   cheat-sheet's Secrets section) → write `<KIT>/tests/.sandbox/aos-home/personal/capabilities/<id>/MOD.md`
   (capability-lifecycle's own: `<KIT>/tests/.sandbox/aos-home/personal/MOD.md` — the `capability-lifecycle` skill's
   `reference/overlay.md`, Which MOD.md).
7. Render into staging, then adapt: `aos-cap render <dir> <skill-id> --out
   <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/skills` per skill, and per agent `aos-cap render <dir>
   --agent <agent> --out <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/agents`, plus any other subtree the
   briefing pins (`adapters/`, say, leaving `__pycache__` and `*.pyc` behind) copied to `rendered/.staging/<id>/`. The tool
   fills names, answers and the household path. Where it prints `adapt:`, run
   `aos-cap adapt <id>` and read what it wrote (the
   `capability-lifecycle` skill's `reference/overlay.md`, The transform). `unfilled:` names an
   answer the interview still owes, or an optional one the user skipped. Fill the slots of a
   copied `adapters/` subtree yourself. Source files stay untouched.
8. **STAGE** per the cheat-sheet's Materialization guide: the render sits in
   `rendered/.staging/<id>/`, nothing live yet, plus the exact native command plan —
   agents (an existing one is adopted only on positive evidence it is this capability's,
   never re-created; none → stop and ask — contract), skill and `uses` symlinks (`aos-cap link <id> --dry-run` prints them; exit 19 → a
   path another entry or a stranger holds, stop; `does not exist` → an agent the plan creates first, or an adopted one: `--adopted <installed name>=<agent>`; check that the paths are the agent you install for: `--adopted main=<agent>` when it is not the harness's default one;
   `by hand:` → place that one per the cheat-sheet; container
   harness → verify the `<KIT>/tests/.sandbox/aos-home/rendered` mount per the cheat-sheet), cron jobs
   (`aos:<cap>:<cron-id>`, single-owner check first), context blocks (markers), MCP servers (`aos-cap mcps <dir>` → each listed agent, per
   `mapping.mcp`), config
   keys, the capability's own tool install line — plus the cheat-sheet's
   standing links, and whatever the root MOD's household
   rules add to each agent this install creates or adopts (the `capability-lifecycle` skill's
   `reference/overlay.md`). Touch
   no harness file yet.
   Install on another agent (or harness): the capability's root skills go to that agent
   instead of `main` (`aos-cap link <id> --agent <target>`); stage links and the manifest's own `mcps` servers only (the render exists; tools, cron jobs and the
   capability's own agents exist once and are not repeated); cron jobs stay with their
   current owner unless the user reassigns.
9. **GATE**: show the full plan, payoff-framed — each artifact → what it does
   for the user — with the staged render's contents (`diff -ruN -x __pycache__ -x '*.pyc'
   <an empty dir> <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>` lists every file). Downloaded skills are shown
   the same way, `<KIT>/tests/.sandbox/aos-home/vendor/.agents/skills` against
   `<KIT>/tests/.sandbox/aos-home/vendor/.staging/.agents/skills`, with their repos named, and always wait for a yes:
   it is a stranger's text and code. Declined → `aos-cap vendor discard`, and install without them. Wait (unless the
   root MOD.md says auto-accept). Declined → `aos-cap discard <id>`, and stop.
10. **EXECUTE** the approved plan: `aos-cap vendor swap` when skills were downloaded,
   `aos-cap swap <id>` puts the render live at
   `rendered/<id>/`, create the agents, then `aos-cap link <id>` (its output is the `--link`
   and `--uses-link` flags of step 11) and the rest of the native plan; `kb:`
   zones → draft grant rows into each target KB's `## Grants` table, user approves.
   A capability's tool may write machine-local files under `<KIT>/tests/.sandbox/aos-home/.aos/` — kb writes
   `kb-principal.yml` (`kb init --principal` fills in a missing one, `kb config set
   principal.id=` changes it) and
   `kb-registry.yaml` (on `kb init`/`kb adopt`). Do **not** create them yourself: the tool
   owns them, the same way `aos-cap` owns the lockfile. Say they exist in the summary so
   the user is not surprised by files nobody mentioned, and leave them out of `record`
   (machine-local state is not a materialized artifact — hashing it would report drift the
   first time the tool touched it).
11. `aos-cap record <id> --version <v> --source-root <root> --artifact
    <render-file>… --link <agent>=<symlink>… --uses-link <agent>=<symlink>… --job <id>…
    --config-key <k>…` (`--job` ids land in `cron_owned`; `<agent>` is `main` or the
    installed agent name; agent renders are `--artifact`s too)
    — `uses` links go to `--uses-link`, never `--link` (exit 19: one owner per link) — `<root>` is
    whichever root step 1 resolved the capability dir in (`upstream` for shipped
    capabilities, `personal` for the user's own); render files go to `--artifact`
    (hashed), symlinks to `--link` (a symlink passed as `--artifact` fails: exit 16 — so a
    tool binary needs `readlink -f $(command -v <tool>)` first, since `uv tool install` puts a
    link on PATH). **`record` replaces the entry
    wholesale**: on an install on another agent or harness, start from `aos-cap show <id>`
    and pass the combined set, never just this install's links.
12. `aos-cap verify <id>` — exit 13 means what you just recorded does not match what is
    on disk (a link that is a copy, a missed render, a hash taken before the transform).
    Fix it now: you still know what you wrote, and the next person to find out would be
    capability-upgrade, months from now. Hooks get the same check from the harness side:
    each one consented and active per the cheat-sheet (its doctor, where the harness has
    one) — a hook the harness skips fails silently.
13. **Who prefers this one?** For each other entry in `aos-cap list` whose manifest `preferred`
    names `<id>`: say what it gains, and ask. Yes → `aos-cap link <that id>`, its new `aos-cap mcps`
    rows per this capability's briefing, its own briefing's wiring for this one, then re-`record` **that** entry with
    the full set (start from `aos-cap show`) and `verify` it. No → leave it; its next upgrade
    offers again.
14. Celebrate specifically: what, where, which cron jobs, degraded modes in effect.
