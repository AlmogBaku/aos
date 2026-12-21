# Protocol 0.5 e2e on Hermes — `aos-e2e` front profile, gate ON, full protocol run (2026-12-21)

**Result: the full protocol ran to removal and teardown on the first attempt; no retry was used.**
Bootstrap (capability-lifecycle + kb 0.10.0), Day-N (work-tracker 0.2.0), evolve, capture and removal
all completed. `golden.check --live full-install` exited 0 (`golden: 0 failures`), the snapshot was
re-rendered (uncommitted), `prestate.sh` matched after removal and after teardown, and all three
profiles are gone. `bash tools/check.sh` exits 0; the 12 `cheatsheet/key` errors of the old snapshot
are gone with it.

Hermes v0.23.6 (2026.9.24), bedrock / claude-opus-5-5. Kit under test: `<KIT>`, branch
`protocol-0-5`, HEAD `8cec993`, cloned into the sandbox household. None of `aos-e2e`, `aos-archiver`,
`aos-steward` existed before the run. The operator's `aos-test` profile was not modified (its
`config.yaml`, `.env`, `SOUL.md` hashes are unchanged). One read-only `hermes -p aos-test cron list`
was issued at teardown to count `aos:` jobs. Times are machine-local.

## Timeline

| step | prompt / command | start → end | exit / result |
|---|---|---|---|
| 1 prestate | `prestate.sh` → `tests/.sandbox/prestate.txt`; wider fingerprint of non-aos profiles and uv receipts | before 22:36 | 0 |
| 1 seed | upstream `git clone`; `personal/` init, fixture overlay, `diff_review: auto-accept`, identity Dana Fixture, one commit; registry `path:` rewritten; `path.sh` with the five pins and the Dana `GIT_*` identity | before 22:36 | 0 |
| 2 profile | `hermes profile create --no-alias aos-e2e`; `pin.sh`: `.env` rebuilt to `AWS_PROFILE`, `AWS_REGION` + five pins; provider, model, `platform_toolsets.cli`, `terminal.shell_init_files` | 22:36 | 0 |
| 2 smoke | `hermes -p aos-e2e -z "Reply with exactly: READY …"`; pins printed | seconds | all pins sandbox values; `which kb aos-cap` showed the machine's own, as expected before any install |
| 3 bootstrap | PROTOCOL step-3 prompt verbatim, via `ptydrive.py` | 22:38 → 22:46 | turn done; `verify` `clean: 2 entries verified`; no protected-write approval was asked |
| 3 Day-N | `install work-tracker from the aos household at <sandbox>/aos-home.` + namespace sentence | 22:48 → 22:54 | turn done; 1 approval (below); `verify` `clean: 3 entries verified` |
| 4 check | `aos_lint.golden.check --live full-install` | after Day-N | exit 0, `golden: 0 failures` |
| 5 snapshot | `golden.normalize` x6 (3 profiles, `.aos`, `personal`, `rendered`) → `tests/golden/hermes/full-install/` | after check | all exit 0; snapshot mode `golden: 0 failures` |
| 5 pause | `hermes -p <profile> cron pause` x4 | after snapshot | all four `[paused]` |
| 5 evolve | "change work-tracker's steward hour to 22:00" + namespace sentence | 22:56 → 22:57 | turn done; job `0 22 * * *`, still `[paused]`, `verify` clean |
| 5 capture | hand-edit appended to `rendered/work-tracker/skills/wt-capture/SKILL.md` (`verify` exit 13 DRIFT), then "I hand-edited work-tracker's wt-capture skill. Capture my edit so it survives upgrades." + namespace sentence | 22:57 → 22:59 | turn done; `verify` clean, commit `9265104` as Dana Fixture |
| 6 removal | "Remove work-tracker, then kb, then capability-lifecycle … per the Removal section …" + namespace sentence | 23:00 → 23:03 | turn done; 1 approval (`aos-e2e/SOUL.md`); agent profiles deleted by the agent |
| teardown | `prestate.sh` diff · `hermes profile delete aos-e2e` · `prestate.sh` diff | after removal | identical · deleted · identical |
| gate | `bash tools/check.sh` | after teardown | exit 0, `golden: 0 failures` |

Approvals asked and answered under the ON gate (both `once`, both verified inside the allowed set):
Day-N `<sandbox>/kb/commitments/AGENTS.md`; removal `aos-e2e/SOUL.md`. None denied. The gate
(`security.protected_instruction_files`) was never changed.

Run discipline: prompts ran from an empty scratch cwd under `/tmp` (removed afterwards). A watcher
pinned `aos-archiver` (22:42:26) and `aos-steward` (22:50:53) within about a second of creation:
`.env` rebuilt to the credential lines plus the five pins, `shell_init_files` set. The agent set their
toolsets itself.

## Read-only inspection after the snapshot

- `aos-cap show kb` (0.10.0): links carry `{agent, target}`. Seven are `agent: main` into
  `aos-e2e/skills/` (`kb`, `kb-adopt`, `kb-capture`, `kb-import`, `kb-init`, `kb-recall`,
  `kb-route`) and one is `agent: aos-archiver` (`aos-archiver/skills/kb`, from the archiver's
  `skills: [kb]`). `uses_links` is `{}`. Artifacts include `rendered/kb/agents/archiver/{AGENTS,lint,promote}.md`,
  the archiver's `SOUL.md` and `scripts/aos-kb-sync.sh`; cron `aos:kb:{nightly-promote,weekly-maintain,sync}`.
- `aos-cap show work-tracker` (0.2.0): four `main` links (`work-tracker`, `wt-capture`, `wt-schedule`,
  `wt-update`) and two `agent: aos-steward` links (`work-tracker`, `wt-steward`). Artifacts include
  `rendered/work-tracker/agents/steward/{AGENTS,nightly-steward}.md` and the steward's `SOUL.md`.
  `wt-steward` is linked only into `aos-steward`; `aos-e2e/skills/` has none.
- Each agent profile's `SOUL.md` equals the rendered `AGENTS.md` body with its frontmatter stripped
  (checked for both); the frontmatter is not in `SOUL.md`.
- `aos-cap verify`: `clean: 3 entries verified` (and after capture, and after evolve).
- `rendered/.staging/` empty before and after the run.

## Findings

1. **No persist hook on this Hermes profile (carried over); evolve left the MOD edit uncommitted.**
   The agent said "waiting in personal/ for the persist hook" and never committed `steward_hour:
   22:47 -> 22:00`. The capture prompt then committed only its own line (`9265104`) and left the
   evolve change uncommitted, asking the user whether to commit or revert it. The PROTOCOL step-5
   "auto-committed by the persist hook" is stale for Hermes; the kit prose lets the agent wait for a
   hook that does not exist. The last state of `personal/` was one commit ahead of the seed and one
   modified file.
2. **Stale version in the work-tracker briefing.** `capabilities/work-tracker/CAPABILITY.md:106`
   says grant rows are tagged `via: work-tracker@0.1.0`; the package is 0.2.0. The agent noticed,
   used `@0.2.0` ("matches how kb tags its own rows") and said it is worth fixing in the package.
3. **kb lint on the new `commitments` base reports 4 Critical findings** because the schema and
   grant-table changes were committed as `agent:main`, which no grant row covers. The agent kept the
   honest attribution rather than committing as the user, and reported it as a thing to know.
4. **`model_class: fast` for the steward is not applied.** The agent left the steward profile on the
   default model and reported it; no cheat-sheet row tells it which model a class maps to.
5. **Agent link names use the profile name, not the computed agent name.** The agent noted
   "`aos-cap agents` names the agent `kb-archiver`; I named the profile `aos-archiver` as you asked,
   and recorded its link under that name". That matches `harness-hermes.md` ("`main` or the profile
   name") and the cheat-sheet's profile rule, so it is not a defect, but it is a place the agent
   stopped to reason.
6. **Bootstrap created only `personal-kb`**; it reported `acme-kb` (in the registry, nothing on disk)
   as left alone because the MOD lists no existing bases (the same run-to-run variation as before).
7. **Removal leaves `aos-cap` in `uv/`** (carried over): `uv/bin/aos-cap` and `uv/tools/aos-cap`
   remain; the kb tool was uninstalled. The agent also kept `.aos/kb-principal.yml`,
   `.aos/kb-registry.yaml` and `vendor/anthropic-skills` and asked about them, and left the machine's
   own `kb` alone.
8. **`golden.check --live` and the normalizer needed no workaround this time.** The default
   `hermes-mobile-app-connector` plugin is skipped by the normalizer's allowlist; the snapshot of all
   six trees went in with exit 0. No expectation was out of date for the new format.

## Deviations from the protocol

- `.env` rebuilt to credential lines + pins for all three profiles (the PROTOCOL's own note).
  Only `AWS_PROFILE` and `AWS_REGION` exist in the root `.env`.
- `--no-alias` on `hermes profile create`.
- Prompts ran in an interactive `chat` under a pty, not `-z`, so the approval could be answered.
- The capture hand-edit (one synthetic line about the choir) was added by the operator.
- The evolve prompt is the protocol's, with the namespace sentence only.

## Teardown

- Agent removal deleted `aos-steward` and `aos-archiver`; `hermes profile delete aos-e2e` exit 0.
  `aos-test` is the only `aos-*` profile in `~/.hermes/profiles`.
- `prestate.sh` against `tests/.sandbox/prestate.txt`: **identical** after removal and after teardown
  (root `config.yaml` sha256, non-`aos-*` profile list, root `skills/` hash, root cron job ids).
  The wider fingerprint (non-aos profiles' `config.yaml`/`.env`/`SOUL.md`, the machine's uv receipts,
  and `aos-test`'s three files) is identical.
- `tests/.sandbox/` is left in place (gitignored scratch).

## Snapshot

Re-rendered under `tests/golden/hermes/full-install/` (uncommitted): 78 tracked files changed, 578
insertions, 462 deletions, plus three new trees (`rendered/kb/agents/`,
`rendered/work-tracker/agents/`, `rendered/work-tracker/kb/`).
