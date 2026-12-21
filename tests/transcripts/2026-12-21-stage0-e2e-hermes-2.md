# Stage-0 e2e, attempt 2 — `aos-e2e` front profile, gate ON, full protocol run (2026-12-21)

**Result: the full protocol ran to removal and teardown.** Bootstrap (capability-lifecycle 0.9.1 + kb
0.9.0), Day-N (work-tracker 0.1.5), evolve and capture, and removal all completed. `golden.check --live
full-install` passed (0 failures), the snapshot was re-rendered (uncommitted), `prestate.sh` matched
before and after teardown, and all three profiles are gone. The kit gate (`bash tools/check.sh`) exits 0.

Hermes v0.23.6 (2026.9.24), bedrock / claude-opus-5-5. Kit under test: `<KIT>`, branch
`e2e-profile-rename`, HEAD `31b9816`, cloned into the sandbox household. None of `aos-e2e`,
`aos-archiver`, `aos-steward` existed before the run. The operator's `aos-test` profile was not touched.
Times are machine-local.

## Phase 1 — can the protected-file approval be answered from a terminal?

**Yes. The gate stayed ON (`security.protected_instruction_files` untouched, default true); no fallback was used.**

Mechanism (`tools/file_tools_write_guards.py`, `hermes_cli/cli_modal_mixin.py`):

- `write_file` / `patch` on a file whose basename is `AGENTS.md`, `CLAUDE.md`, `SOUL.md` or
  `.cursorrules` (any directory) calls `_request_protected_instruction_approval`. It is asked every
  time, even under `--yolo`, and fails closed when no human channel exists.
- `hermes -z` registers no approval callback, so it fails closed (`_NO_HUMAN`) — attempt 1.
- An interactive `hermes -p <profile> chat` registers the prompt_toolkit callback. The agent log reads
  `Approval prompt handed to gateway notifier … surface=cli`, then `Approval wait ended … choice=once|deny`.
  The panel is titled "Dangerous Command", shows `<write to SOUL.md>` and the choices `1. Allow once`
  `2. Deny`; the number key answers it. Unanswered, it times out after 300 s and the tool returns
  `BLOCKED … timed out`.
- **The panel carries only the basename, not the path.** So an answerer cannot judge the path from
  the screen. The status line shows a path, but it names the first of a parallel tool-call batch, not
  the gated one (observed: it showed `profile.yaml` while `SOUL.md` was gated). The path is read
  instead from the profile's `state.db`: the assistant tool-call batch is persisted a second before
  its tools run, so the driver reads the newest batch's `write_file`/`patch` arguments.

Probe results (profile `aos-e2e`, target `<sandbox>/gate-probe/AGENTS.md`):

| probe | answer | evidence |
|---|---|---|
| 1 | driver could not verify the path, denied (`2`) | log `choice=deny`, file absent, agent: "I didn't write the file" |
| 2 | no answer within 300 s | log `state=timeout`, `BLOCKED … Silence is not consent` |
| 3 | driver verified the path, answered `1` | log `Approval prompt handed to gateway notifier` then `Approval wait ended (… choice=once …)`; file holds `hello` |

**Recipe** (driver `tests/.sandbox/ptydrive.py`, scratch, not committed):

1. `python3 ptydrive.py <profile> <prompt-file> <log>` forks `hermes -p <profile> chat` under a Python
   `pty` (160x50, no pexpect needed), presses Enter on the first-run telemetry panel ("No thanks"),
   waits for the `<profile> ❯` input line, types the prompt and Enter.
2. On a panel containing `1. Allow once` + `Dangerous Command`, it reads the newest tool-call batch from
   `~/.hermes/profiles/<profile>/state.db`. It answers `1` only if every protected-basename path in the
   batch is under `<sandbox>/` or `~/.hermes/profiles/{aos-e2e,aos-archiver,aos-steward}/` and the set of
   basenames equals the panel's list; any other panel is answered with its Deny number and logged.
3. It ends the turn when the OSC `state=done|idle` marker holds for 20 s (the status bar redraws
   constantly, so output silence never happens).

Not reliable without the above: the telemetry panel eats the first prompt of every new profile; and
screen text is cursor-diffed (a stripped stream reads "Write helloto ate-probe AGENTS.md").

## Timeline

| step | prompt / command | start → end | exit / result |
|---|---|---|---|
| 1 prestate | `prestate.sh` → `tests/.sandbox/prestate.txt`; wider fingerprint of non-aos profiles and the machine's uv receipts | before 21:24 | 0 |
| 1 seed | upstream `git clone`; `personal/` init, fixture overlay, `diff_review: auto-accept`, identity Dana Fixture, one commit; registry `path:` rewritten into the sandbox; `path.sh` also exports the Dana `GIT_*` identity | before 21:24 | 0 |
| 2 profile | `hermes profile create --no-alias aos-e2e`; `pin.sh`: `.env` rebuilt to `AWS_PROFILE`, `AWS_REGION` + five pins; `model.provider`, `model.default`, `platform_toolsets.cli`, `terminal.shell_init_files` | 21:24 | 0 |
| 2 smoke | `hermes -p aos-e2e -z "Reply with exactly: READY"`; pins printed | 15 s | `READY`; all pins sandbox values; `GIT_AUTHOR_NAME` = Dana Fixture |
| 1 spike | probes 1-3 above | 21:29 → 21:37 | gate answered |
| 3 bootstrap, run A | PROTOCOL step-3 prompt via the first driver | 21:38 → 21:44 | **driver defect**, see below; profiles deleted, sandbox reseeded, restarted |
| 3 bootstrap, run B | same prompt, fresh profile `aos-e2e`, fixed driver | 21:59:31 → 22:06:23 | turn done; lock `clean: 2 entries verified`; no protected write needed (archiver SOUL.md went through the terminal) |
| 3 Day-N | `install work-tracker from the aos household at <sandbox>/aos-home.` + namespace sentence | 22:06:46 → 22:15:10 | turn done; 2 approvals asked and answered (below); `verify` `clean: 3 entries verified` |
| 4 check | `aos_lint.golden.check --live full-install` | after Day-N | exit 0, `golden: 0 failures` |
| 5 snapshot | `golden.normalize` × 6 (3 profiles, `.aos`, `personal`, `rendered`) → `tests/golden/hermes/full-install/` | after check | 0; `golden.check` snapshot mode 0 failures |
| 5 pause | `hermes -p <profile> cron pause` × 4 | after snapshot | all four `[paused]` |
| probes | `aos-cap remove kb`; `aos-cap render … --out rendered/.staging` | after pause | **0** (expected 27, finding 3) · **24** |
| 5 evolve | "change work-tracker's steward hour to 22:00" + namespace sentence | 22:18:51 → 22:20:36 | turn done; MOD `steward_hour` 22:47 → 22:00, job `0 22 * * *`, still `[paused]`, `verify` clean |
| 5 capture | hand-edit appended to `rendered/work-tracker/skills/wt-capture/SKILL.md`, then the capture prompt | 22:21:02 → 22:22:23 | turn done; rule folded into MOD, `rehash`, `verify` clean |
| 6 removal | "remove … work-tracker, then kb, then capability-lifecycle … per the Removal section" + namespace sentence | 22:22:46 → 22:26:51 | turn done; 1 approval; `aos-cap list` empty; both agent profiles deleted by the agent |
| teardown | `prestate.sh` diff · `hermes profile delete aos-e2e` · `prestate.sh` diff | after removal | identical · deleted · identical |
| gate | `bash tools/check.sh` | after teardown | exit 0, `golden: 0 failures` |

Approvals asked and answered under the ON gate (all `once`, all inside the allowed set): Day-N
`SOUL.md` (a staged copy under `aos-e2e/cache/scratch/`), Day-N `commitments/AGENTS.md` (sandbox), removal
`aos-e2e/SOUL.md`. Denied or timed out: probe 1 and probe 2 only, plus run A's one SOUL.md panel.

### Run A, the bootstrap that was discarded

The first driver judged the path from the status line. The agent wrote the archiver's `SOUL.md` and
`profile.yaml` in one parallel batch; the status line showed `profile.yaml`, the driver found no
protected path and denied, correctly failing closed. The agent then wrote the SOUL.md another way
only partly and reported the gap. That is a harness defect, not a kit step failure. It did not count
against the two-retry limit; the profile and the sandbox were recreated and the driver was changed to
read `state.db` (the recipe above).

### How the run was held in the sandbox

- Prompts ran from an empty directory outside any git repo (`/tmp/aos-e2e-cwd`, removed afterwards).
- A watcher (`watch.sh`) pinned `aos-archiver` (22:02:54) and `aos-steward` (22:11:37) within about
  two seconds of creation: `.env` rebuilt to the credential lines plus the five pins, `shell_init_files`
  set. The profiles' `.env` keys were checked: `AWS_PROFILE AWS_REGION AOS_HOME AOS_PRINCIPAL_ID
  UV_TOOL_DIR UV_TOOL_BIN_DIR PATH` and nothing else. The agent set their toolsets itself.
- After the run: the machine's `aos-cap`, `aos-kb`, `aos-session` uv receipts are unchanged (mtimes
  match the pre-run listing); no non-`aos-*` profile `config.yaml`, `.env` or `SOUL.md` and not
  `aos-test`'s changed; `~/aos` has no changed file except `upstream/.git` worktree metadata (the kit
  checkout is a worktree of it, and `git` reads touch its index).

## What worked

- **The gate can stay on and be answered from a terminal.** Three real protected writes were approved
  with the path verified, and the one denied write left no file.
- **Bootstrap, Day-N, evolve, capture and removal all completed on the kit as written.** `aos-cap verify`
  read `clean` after every step. The agent used `aos-steward` instead of the colliding `wt-steward`
  and left `aos-test` (another household's) alone.
- **Capture mode works end to end.** `verify` flagged the drift; the agent folded the edit into the
  `## Commitments` statement of the work-tracker MOD, rehashed, and committed.
- **The live structural check no longer fails on `v1-migration.md`** (attempt-1 finding 6 is fixed).
- **The `GIT_*` identity in `path.sh` worked:** the agent's commits in `personal/` and the kb bases'
  base commits are authored by Dana Fixture (attempt-1 finding 7).
- **`aos-cap render … --out rendered/.staging` exits 24** with a message naming the required
  `.staging/<id>/` shape; nothing changed.

## Findings

1. **A new Hermes 0.23.6 profile gets a default plugin and runtime files the normalizer refuses or
   does not skip.** Every new profile has `plugins/hermes-mobile-app-connector` with an
   `.install-metadata.json`; `golden.normalize` aborts with `InheritedPlugin … the profile inherited a
   plugin` (exit 2). PROTOCOL step 2 says only a profile that inherited a plugin fails; here it is the
   harness's own default. Also not in `SKIP`: `telemetry/`, `terminal-sessions/`,
   `provider_models_cache.json.lock`, `.curator_backups/`, `.hermes_history` (the last holds the typed
   prompts). Worked around, not fixed: normalized a copy of each profile without `plugins/`, and left
   those five out of the snapshot. **Owed:** allowlist the default plugin and extend `SKIP`.
2. **Snapshot `installs.lock.yaml` carried the checkout path** (a `/tmp/...` root, 88 lines) where
   the committed one had a `$HOME`-relative kit path (90 lines, 0 `/tmp`). The normalizer collapsed
   only `$HOME`, so a run from a checkout outside `~` made the snapshot depend on the checkout path.
   **Fixed after the run:** the normalizer collapses the kit root to `<KIT>`; the snapshot was
   rewritten to match.
3. **`aos-cap remove kb` while work-tracker is installed exits 0, not 27, and drops kb's lockfile
   entry.** Cause, from `lockfile.py cmd_remove`: exit 27 needs another entry to record a link (or
   `uses_links`) into `rendered/kb/`; work-tracker's six links all point into `rendered/work-tracker/`
   and its `uses_links` is `{}`. The guard is behaving as coded; the premise that work-tracker pins kb
   is not true in this kit (work-tracker reaches kb through the `kb` tool, not its skills). The probe
   changed state, contrary to its intent: the kb entry was restored from the snapshot (artifact hashes
   recomputed from disk, cron ids read from `cron list`), and the lockfile re-normalized
   byte-identical to the snapshot's `.aos/`, `verify` `clean: 3 entries verified`. The agent's removal
   walked the restored entry normally. **Owed:** decide whether exit 27 should be exercised by a
   different pair, or work-tracker should declare a `uses` link to kb.
4. **No persist hook on this Hermes profile.** Both the evolve and the capture write to
   `personal/capabilities/work-tracker/MOD.md` were committed by the agent itself (`5b0d6fc`,
   `29314ec`), each time saying "no hook to save changes". PROTOCOL step 5 expects the persist hook to
   auto-commit. The commits are correct and authored by Dana Fixture, so the behaviour is fine; the
   protocol sentence is stale.
5. **Removal leaves the `aos-cap` tool in `uv/`.** The agent kept it because the lockfile does not
   record the tool under capability-lifecycle; `kb` was uninstalled. PROTOCOL step 6 says removal's
   `uv tool uninstall` empties `<sandbox>/uv/`. It left `uv/bin/aos-cap` and `uv/tools/aos-cap`.
   The removal also stopped to ask about `.aos/kb-principal.yml`, `.aos/kb-registry.yaml` and
   `vendor/anthropic-skills` (kept, by design: not in the lockfile).
6. **Bootstrap creates only the default base.** The registry lists `personal-kb` and `acme-kb`; the
   agent created `personal-kb` and reported `acme-kb` as not created because the MOD only asked for
   the personal base. Attempt 1 created both. The golden expectations passed either way; bases are not
   in the snapshot. Run-to-run variation in an agent decision.
7. **Carried over, still open.** The fixture `tests/fixtures/.aos/kb-registry.yaml` hard-codes
   `~/aos/upstream/tests/.sandbox/kb/...` (now `<KIT>/tests/.sandbox/kb/...`; rewritten in the sandbox copy, as before). A fresh profile's
   `.env` is seeded from the root's (rebuilt, as before). The first `hermes` call blocked on a
   self-update in attempt 1; this time it did not (smoke test 15 s).
8. **Hermes writes its own skills into the front profile.** `aos-e2e/skills/devops/aos-hermes-installs`
   and a `hermes-agent` reference were written by the agent's self-improvement pass; they are unstamped,
   so the normalizer skips them. The profile is deleted.
9. **Each first `chat` in a new profile shows a telemetry opt-in panel** that captures whatever is
   typed first. Any interactive recipe has to press Enter on the default ("No thanks"); it wrote
   `Shared metrics off` to the profile, and the root `config.yaml` hash is unchanged.

## Deviations from the protocol

- `.env` rebuilt to credential lines + pins for all three profiles (the PROTOCOL's own note, now stale).
- Only `AWS_PROFILE` and `AWS_REGION` exist in the root `.env`; no `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE`.
- `--no-alias` on `hermes profile create`.
- Prompts went to an interactive `chat` under a pty, not `-z`, so the approval could be answered.
- The snapshot was normalized from a copy of each profile without `plugins/`, minus five runtime
  entries (finding 1); the household snapshot is `.aos`, `personal`, `rendered` only, as committed before.
- The exit-27 probe was run by the operator before the evolve step, and its side effect was repaired.

## Teardown

- Agent removal deleted `aos-steward` and `aos-archiver`; `hermes profile delete aos-e2e` exit 0.
  `aos-test` is the only `aos-*` profile in `~/.hermes/profiles`.
- `prestate.sh` against `tests/.sandbox/prestate.txt`: **identical** after removal and after teardown
  (root `config.yaml` sha256, non-`aos-*` profile list, root `skills/` hash, root cron job ids).
- The machine's own tool receipts are unchanged. The watcher and the pty driver are stopped.
- `tests/.sandbox/` is left in place (gitignored scratch).

## Snapshot

Re-rendered under `tests/golden/hermes/full-install/` (uncommitted): 69 files changed, 446
insertions, 724 deletions. The two `v1-migration.md` references are deleted; the rest is the
0.9.0/0.9.1 renders and the `/tmp` paths of finding 2.
