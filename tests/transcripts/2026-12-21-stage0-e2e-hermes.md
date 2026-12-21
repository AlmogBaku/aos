# Stage-0 e2e — `aos-e2e` front profile, STOPPED at the Day-N install (2026-12-21)

**Result: incomplete.** Bootstrap (capability-lifecycle 0.9.1 + kb 0.9.0) installed and verified clean.
The Day-N work-tracker install stopped three times on a Hermes write gate, not on the kit. No
snapshot was taken and the golden snapshot is unchanged. Evolve, capture and removal by the agent
were not run. Teardown was done by `hermes profile delete`, and `prestate.sh` matched.

Hermes v0.23.6 (2026.9.24), bedrock / claude-opus-5-5, disposable `aos-e2e` / `aos-archiver` /
`aos-steward` profiles, household at `tests/.sandbox/aos-home`, upstream cloned from branch
`e2e-profile-rename` (`cd56512`, working tree clean). None of the three profiles existed before the
run. The operator's own `aos-test` profile was not touched.

The machine clock stepped from 02:2x to 14:00 between two commands (the host's clock is not
reliable; compare durations, not wall times). Times are machine-local.

## Timeline

| step | prompt / command | start → end | exit |
|---|---|---|---|
| 1 prestate | `prestate.sh` → `tests/.sandbox/prestate.txt`, plus a wider fingerprint | 02:00 | 0 |
| 1 seed | upstream `git clone`; `personal/` `git init`, fixture overlay copied, `diff_review: auto-accept`, identity Dana Fixture, one seed commit; `.aos/kb-registry.yaml` from the fixture | 02:01 | 0 |
| 2 profile | `hermes profile create --no-alias aos-e2e`; `config set` `model.provider`, `model.default`, `platform_toolsets.cli` `[terminal, file, skills, cronjob]`, `terminal.shell_init_files` + `<sandbox>/path.sh`; `.env` rebuilt to the two credential lines + the five pins (finding 1) | 02:01 | 0 |
| 2 smoke | `hermes -p aos-e2e -z "Reply with exactly: READY"` | 4 min 21 s (finding 2) | 0, `READY` |
| 2 smoke pins | print `AOS_HOME`, `AOS_PRINCIPAL_ID`, `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, first PATH entry | 02:06 (11 s) | 0, all five sandbox values |
| 3 bootstrap, attempt 1 | PROTOCOL step-3 prompt, verbatim | 02:06 → 02:15 (8 min 16 s) | 0; stopped before `kb init` (finding 3) |
| 3 bootstrap, attempt 2 | same prompt + "Resume the install … registry paths were corrected to sit inside the sandbox" | 02:15 → 02:17 (2 min 12 s) | 0; both bases created, `kb lint` 0/0 |
| 3 Day-N, attempt 1 | `install work-tracker from the aos household at <sandbox>/aos-home.` + namespace sentence | 02:17 → 02:22 (4 min 29 s) | 0, `Input required; detached` (finding 4) |
| 3 Day-N, attempt 2 | same prompt, verbatim | 02:23 → 02:24 (1 min 24 s) | 0; asked adopt/leave/delete for the half-made `aos-steward` (finding 5) |
| 3 Day-N, attempt 3 | after deleting that profile and its renders and links, `approvals.mode off` on `aos-e2e`; same prompt | 14:00 → 14:05 (5 min 8 s) | 0, `Input required; detached` (finding 4) |
| 4 check | `aos_lint.golden.check --live full-install` | after attempt 3 | 1, `golden: 1 failures` (finding 6) |
| 5 snapshot / pause / evolve / capture | not run | — | — |
| 6 removal by the agent | not run; profiles deleted directly | — | — |
| teardown | `hermes profile delete` × 3 · `prestate.sh` diff | 14:09 | 0 · identical |
| gate | `bash tools/check.sh` (snapshot mode, snapshot unchanged) | after teardown | 0, `golden: 0 failures` |

The namespace sentence: *"Agents go in aos-<agent id> profiles; profiles outside aos-* are
another household's — never adopt, modify or count them."* The bootstrap prompt carried it,
reworded as in the PROTOCOL, with `aos-e2e` as the front agent.

### How the run was held in the sandbox

- **Prompts ran from an empty directory outside any git repo**, as on 2026-11-13.
- **Agent profiles were pinned by a watcher.** It appended the two credential lines and the five pins
  to each new `aos-*` profile's `.env` and set `terminal.shell_init_files`. `aos-archiver` was pinned
  at 02:11:04 and `aos-steward` at 02:21:51, within about a second of each creation.
- **A wider fingerprint** (non-`aos-*` profiles, the real household's files, the machine's `aos-cap`,
  `aos-kb`, `aos-session` uv tools and their links) was taken before and after. No non-`aos-*` profile
  `config.yaml`, `.env` or `SOUL.md`, and not `aos-test`'s, has an mtime after the start. The tool
  receipts are unchanged. A byte-level comparison of whole profile directories is not meaningful here:
  running profiles keep rewriting their own state.
- **The real household moved during the run, by other processes.** `~/aos/upstream/.git/objects` and
  `~/aos/personal/.git/objects` have mtimes inside the run window. No profile of this run had
  `AOS_HOME` pointing there. See "Unsure" in the report.

## What worked

- **Bootstrap installs on 0.9.1 / 0.9.0.** The agent read BOOTSTRAP, rendered, gated and swapped
  `capability-lifecycle` and `kb` into `rendered/`, linked 11 + 8 skills, created `aos-archiver`
  (toolsets `terminal`, `file`, `skills`; `AOS_AGENT=agent:archiver`) and set the three `aos:kb:*`
  jobs. `aos-cap verify` read `clean` at each step.
- **The name gate stayed clean** on a fresh `aos-e2e`.
- **Day-N loads the materialized `capability-install`.** Attempt 3 got furthest. It rendered
  work-tracker, swapped it, linked 4 + 2 skills, created `aos-steward`, created the
  `aos:work-tracker:nightly-steward` job, created the `commitments` base and recorded
  `work-tracker@0.1.5` in the lockfile (`verify`: `clean: 3 entries verified`). It stopped at the
  three protected writes it still owed.
- **Teardown restored the pre-state.** `prestate.sh` was identical. `aos-test` is the only `aos-*`
  profile left. The sandbox `uv/` still holds `aos-cap` and `kb`, because the agent's removal was
  never run. The machine's own tools were never touched.

## Findings

1. **Hermes 0.23.6 seeds a fresh profile's `.env` from the root `.env`.** The profile came with 49
   keys, about 15 of them integration credentials (the root's channel tokens are left out). The
   PROTOCOL says a fresh profile has only its own. The operator rebuilt `aos-e2e`'s `.env` to the two
   named credential lines and the five pins before any prompt. **The watcher did not strip
   `aos-archiver` / `aos-steward`**, which therefore also carried the seeded keys. PROTOCOL step 2 is
   out of date and should say to strip them.
2. **The first `hermes` call after a pending self-update blocks for minutes.** The smoke test sat in
   `source_completion.py --finish-update` for about four minutes with no output. It looked like the
   `auth.lock` hang the PROTOCOL describes, but `ps` showed the update child busy on disk.
3. **The fixture's `kb-registry.yaml` hard-codes `~/aos/upstream/tests/.sandbox/kb/...`.** The sandbox
   household is `tests/.sandbox/aos-home`, so those paths resolve inside the *real* household's clone.
   The bootstrap agent noticed and stopped before `kb init` (correct), asked which path to use, and
   offered to init inside `~/aos`. The operator rewrote the two `path:` lines to
   `<sandbox>/kb/...`, then re-ran. **Owed:** make the fixture path household-relative or have the
   PROTOCOL's seed step rewrite it. This is the 0.5.0 one-aos-home change leaving the fixture behind.
4. **Hermes 0.23.6 gates writes to agent-instruction files, and `-z` cannot answer.** `write_file` or
   `patch` on a file named `SOUL.md` or `AGENTS.md` sends an approval prompt, and a `-z` run exits with
   `Input required; detached without cancelling. Resume this session interactively.` The gate is
   `security.protected_instruction_files`, not `approvals.mode`: setting `approvals.mode off` did not
   change it. The log lines were `BLOCKED: write to protected agent-instruction file(s) (AGENTS.md)
   approval prompt timed out without a user response` and `Approval prompt handed to gateway
   notifier … surface=cli`. Day-N's installer must write the steward's `SOUL.md`, two grant rows into
   the `commitments` base's `AGENTS.md`, and `actions/AGENTS.md`. Bootstrap's equivalent writes
   (the archiver's `SOUL.md`, the base grants from the template) went through the terminal or the
   `kb` tool and did not hit it. The gate's own message forbids retrying through the terminal, so a
   cheat-sheet note is not enough: the harness sheet needs to say which writes an unattended
   install can make. **Not worked around.** Retries were spent, and turning the gate off is the
   operator's choice.
5. **A half-finished install leaves the profile that the next run asks about.** Attempt 2 found
   `aos-steward` (created, no lockfile entry, no links, no jobs) and applied the contract's adoption
   rule correctly: it did not adopt, asked adopt / leave / delete, and made no change. That is the
   desired behaviour and it cost one attempt. It also found the live render and the four links from
   attempt 1, none in the lockfile.
6. **`aos_lint.golden.check --live full-install` fails on a stale expectation, not on the install.** The
   only failure was `expected front:skills/kb-import/reference/v1-migration.md`. The file belongs to
   the removed `kb migrate` (this change set), and `tests/golden/expectations/` still lists it. The
   check still named every other expected path as present, including work-tracker's, at the point
   Day-N stopped. **Owed:** drop that path from the expectations and the snapshot.
7. **kb base commits are authored by the machine's global git identity.** The first commit in
   `personal-kb` and `acme-kb` was `<operator name> <dana@example.com>`: the principal's email, the operator's
   global `user.name`. The bases live under `tests/.sandbox/kb/`, which no snapshot covers.
8. **The agent saved its own skill.** In `aos-e2e/skills/devops/` it created `aos-hermes-install` (its
   install notes) and appended to it on attempt 2. It is not in the lockfile and would be an
   unexplained directory in a snapshot. The profile is deleted, so nothing remains.
9. **New behaviours of this change set were not reached.** `aos-cap remove` exit 27, `render --out`
   exit 24 and the upgrade/evolve gate wording are exercised by removal, upgrade and evolve, which
   were not run. The agent's own stage-in `render --out <staging>` calls in bootstrap and Day-N
   succeeded, and its diff gate and `swap` ran in order. The removed `kb migrate` shows up only as the stale
   `v1-migration.md` expectation (finding 6).

## Deviations from the protocol

- **`.env` was rebuilt for `aos-e2e`** to only the credential lines and pins (finding 1).
- **Only `AWS_PROFILE` / `AWS_REGION` were copied.** The root `.env` carries no `SSL_CERT_FILE` /
  `REQUESTS_CA_BUNDLE`.
- **`kb-registry.yaml` paths were rewritten** inside the sandbox between bootstrap attempts 1 and 2
  (finding 3).
- **`--no-alias`** on `hermes profile create`, so no wrapper script landed in `~/.local/bin`.
- **`approvals.mode off`** was set on `aos-e2e` for Day-N attempt 3. It made no difference (finding 4).
- **Day-N attempt 3 followed a clean-up** of attempt 1's leftovers (`aos-steward`, the four links,
  `rendered/work-tracker/`), done by the operator, not by the agent.
- **No snapshot, no pause, no evolve, no capture, no agent removal.** The aos-* jobs were never
  paused. They died with their profiles, minutes after creation and well before any hour they name.

## Teardown

- `hermes profile delete aos-steward`, `aos-archiver`, `aos-e2e`: all exit 0. `aos-test` is the only
  `aos-*` profile in `~/.hermes/profiles`.
- `prestate.sh` against `tests/.sandbox/prestate.txt`: **identical** (root `config.yaml` sha256, the
  non-`aos-*` profile list, the root `skills/` hash, the root cron job ids).
- The machine's `aos-cap`, `aos-kb`, `aos-session` uv receipts are unchanged.
- `tests/.sandbox/` is left in place, including `uv/{bin,tools}`, the household and the two bases.
- The watcher was stopped.

## Snapshot

None. `tests/golden/hermes/` is unchanged.
