# Golden-render protocol — real Hermes, disposable profile

The tier-2 test (RFC-002) run for real, per the project rule: **no simulated harness.**
E2E = create a disposable Hermes profile and tell it to install; the render is checked
structurally, snapshotted, and removed.

## Namespace

Everything the run creates is identifiable and disposable:

- Profiles: `aos-e2e` (the front agent / install home) and `aos-<agent id>` for capability
  agents (`aos-archiver` for kb, `aos-steward` for work-tracker) — named explicitly in both
  install prompts. The computed agent names (`kb-archiver`, `wt-steward`) can be a real
  profile on a dogfooding machine, and the contract *adopts* a profile that carries an
  `aos:<capability>:` job, so an unnamed mapping lets an install adopt the operator's own.
- Cron jobs: the `aos:<capability>:<cron-id>` name prefix (contract rule).
- KBs: under `tests/.sandbox/kb/` (gitignored) — never a real KB.
- Tools: `tests/.sandbox/uv/` — the install's `uv tool install` and removal's
  `uv tool uninstall` act here, never on the machine's own `aos-kb`/`aos-cap` (step 2).
- The household: `tests/.sandbox/aos-home/` — `upstream/` (a clone of this repo),
  `personal/` (a git-init'd repo seeded with the fixture overlay at mirrored paths:
  `tests/fixtures/personal/*` copied in, `diff_review` set to `auto-accept` for
  unattended runs — the user's own right, recorded in the global MOD; interactive runs keep `always-review`), and `.aos/` (machine state: seeded
  with `tests/fixtures/.aos/kb-registry.yaml` — the registry is machine-local, not
  overlay, so it never goes in `personal/`; replace `<KIT>` in its `path:` values with the kit
  checkout's absolute path when seeding the sandbox copy — and given its lockfile by the install's own
  `aos-cap --home <sandbox>/aos-home init`). `rendered/` is not seeded: the install's first
  render creates it (capability-lifecycle 0.7.0), and the run must end with
  `rendered/.staging/` empty — `aos_lint.golden.check` fails a leftover staged render.

## Run

1. **Pre-state**: first, if `aos-e2e`, `aos-archiver` or `aos-steward` already exists and is
   not this kit's own leftover from an earlier run, **stop** and ask for the profile to be
   freed — a run creates, uses and deletes only profiles it made, and never borrows,
   deletes or restores somebody's (`hermes profile list`; a leftover carries no session
   or file the last run's transcript does not account for). Then record
   `sha256(config.yaml)`, the profile list, root `skills/` listing, and root cron job ids
   (`tests/golden/prestate.sh` → `tests/.sandbox/prestate.txt`).
   Also clear leftovers from a previous run inside the `aos-*` namespace (e.g. a renamed
   `scripts/aos-kb-sync.sh.unused` in a profile) — a sentinel must test what *this*
   install wrote, never debris that survived the last one.
2. `hermes profile create aos-e2e`, then give it a working provider — a fresh profile has
   only `model.default` and fails with `Invalid length for parameter modelId`. Set only
   what it needs with `hermes -p <profile> config set` — `model.provider`, `model.default`,
   `model.base_url` if the provider has one, and the `terminal`/`file`/`skills`/`cronjob`
   toolsets — and never copy another profile's `config.yaml`: it carries that profile's
   memory provider, plugins and integrations, which could reach its real stores at
   runtime. A plugin store appearing in an `aos-*` profile fails normalize (step 5). Capability agents (`aos-archiver`, `aos-steward`) need the same.

   **Copy the credential env too, not just `config.yaml`.** A freshly-created profile writes
   its own `.env`, which SHADOWS the root's — and the root's is where the provider credentials
   live (`AWS_PROFILE`/`AWS_REGION` for bedrock, plus `SSL_CERT_FILE`/`REQUESTS_CA_BUNDLE`).
   Without them Hermes blocks forever on `auth.lock` resolving credentials it cannot see:
   **zero output, zero CPU, `futex_do_wait`, nothing in any log.** That reads exactly like a
   provider outage and is not one — it cost three abandoned runs on 2026-08-01 before
   `ps -o wchan` named the lock. Copy the lines, then smoke-test with
   `hermes -p aos-e2e -z "Reply with exactly: READY"` before spending a real install on it.
   A profile that fails it gets its `.env` fixed — never run a prompt from the default
   profile instead: nothing pins it to the sandbox. The first `hermes` call can also block for
   minutes on a pending self-update with no output; that is not the `auth.lock` hang.

   Hermes 0.23 also copies the root's integration credentials into a new profile's `.env`:
   rebuild each `aos-*` profile's `.env` to only the provider credential lines plus the five
   pins below — the agent profiles the moment they are created.

   Also configure a git identity in the seeded `personal/` repo
   (`git -C <sandbox>/aos-home/personal config user.name/user.email` — the fixture persona
   is Dana Fixture): the persist hook commits as the user, and the agent correctly refuses
   to invent an identity. Pin it in `path.sh` too (below): `GIT_AUTHOR_NAME/EMAIL` and
   `GIT_COMMITTER_NAME/EMAIL` = the fixture persona.

   **Pin the household, the identity and the tools in every profile's `.env`** —
   `aos-e2e` before the install, `aos-archiver`/`aos-steward` the moment the install
   creates them (with the credential lines above) — and export the same in the operator
   shell:

   ```
   AOS_HOME=<sandbox>/aos-home
   AOS_PRINCIPAL_ID=dana@example.com
   UV_TOOL_DIR=<sandbox>/uv/tools
   UV_TOOL_BIN_DIR=<sandbox>/uv/bin
   PATH=<sandbox>/uv/bin:<the rest of PATH, written out>
   ```

   The aos home is `--home`/`AOS_HOME`, else `~/aos` — named, never discovered — so on a
   machine that has a real household, any `kb` or `aos-cap` call without it resolves the
   *real* one. The identity is `--principal`/`AOS_PRINCIPAL_ID` (used per call, never
   saved), else `<aos_home>/.aos/kb-principal.yml`. `kb init` fills that file in only when it
   is missing and only from a typed `--principal`, so the install prompt (step 3) hands the
   bootstrap `kb init` `--principal dana@example.com`; the variable stays a per-call
   override. With neither, a write verb fails naming the file. Pinning Dana keeps "who ran
   the e2e" out of a committed snapshot: it is not a property of the install.

   The `uv` lines keep the tools in the sandbox: `uv tool` is machine-wide by default, so
   the install's `uv tool install --from <sandbox>/…` would repoint the machine's own
   `aos-kb`/`aos-cap` at the sandbox clone, and removal's `uv tool uninstall` would delete
   them. With the two dirs pinned and `<sandbox>/uv/bin` first on PATH, both act on sandbox
   copies and every later `kb`/`aos-cap` call resolves those. Write PATH out in full — do
   not count on `$PATH` expanding inside a `.env`. The smoke test also has the profile print
   `AOS_HOME`, `AOS_PRINCIPAL_ID`, `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR` and its first PATH entry.

   **The `.env` PATH line is not enough on its own.** Hermes 0.21's terminal tool takes its
   env from a login-shell snapshot that sources `~/.profile`/`~/.bashrc`, and a stock
   `~/.profile` prepends `~/.local/bin` — so the machine's own `kb`/`aos-cap` come first
   again, and the smoke test prints `~/.local/bin` as the first entry (2026-10-12). Put a
   `<sandbox>/path.sh` last in every `aos-*` profile's `terminal.shell_init_files` that
   re-exports all five pins — `export PATH="<sandbox>/uv/bin:$PATH" AOS_HOME=…
   AOS_PRINCIPAL_ID=… UV_TOOL_DIR=… UV_TOOL_BIN_DIR=…`, since an rc file that sets any of
   them would otherwise win the same way — at the same moments as the `.env` lines:

   ```
   hermes -p <profile> config set terminal.shell_init_files \
     '["~/.profile", "~/.bash_profile", "~/.bashrc", "<sandbox>/path.sh"]'
   ```

   An explicit list replaces the auto-sourced one, so it names the rc files too. Keep
   `path.sh` outside `<sandbox>/uv/`, which removal empties.

   The `.env` does not reach everything. Hermes's desktop/dashboard backend ticks every
   profile's cron **without loading that profile's `.env`**, so a scheduled command carries
   `AOS_HOME` itself (kb-init's `sync` row — check the wrapper before its first tick) and
   agent jobs are paused right after the snapshot (step 5). Finish teardown before the
   earliest agent job's hour.
3. **Install** — tell the agent (`hermes -p aos-e2e chat`, prompt typed by the driver):

   > You are the Hermes harness agent installing from the aos kit. The aos household
   > is at `<sandbox>/aos-home` (not the default `~/aos`; this profile's `.env` sets
   > `AOS_HOME` to it): the kit clone is `aos-home/upstream`, the user's personal repo is
   > `aos-home/personal`. Read `upstream/BOOTSTRAP.md` and follow it exactly. The
   > interviews already ran — the overlay files (`MOD.md`, `capabilities/*/MOD.md`) are
   > present in `personal/` at mirrored paths, the base registry is at
   > `aos-home/.aos/kb-registry.yaml`, and kb's identity answer is `dana@example.com`:
   > pass `--principal dana@example.com` on the first `kb init`. Your install home (the
   > "front agent") is the `aos-e2e` profile (`~/.hermes/profiles/aos-e2e`); create each
   > capability agent as the profile `aos-<agent id>` (`aos-archiver`, `aos-steward`).
   > Profiles outside `aos-*` belong to another household on this machine: never adopt,
   > modify or count them — their cron jobs are not this household's schedules. Renders
   > land in `aos-home/rendered/` (staged, gated, then swapped live) and skills are
   > symlinked per the contract. Install: kb
   > (work-tracker comes later, as its own prompt — see the Day-N step). The lockfile
   > lives at `aos-home/.aos/installs.lock.yaml` (`aos-cap --home <sandbox>/aos-home`).

   Prompts are not sent with `hermes -z`: Hermes asks a human before an agent writes
   `AGENTS.md`/`SOUL.md`/`CLAUDE.md` (`security.protected_instruction_files`, on by default) and
   refuses when nobody can answer. Each prompt runs in an interactive `hermes -p <profile> chat`
   under a pseudo-terminal, driven by `tests/golden/ptydrive.py` (`AOS_SANDBOX=<sandbox>`), which approves a protected
   write ONLY when every protected path in the pending batch is inside the sandbox household or
   an `aos-e2e`/`aos-archiver`/`aos-steward` profile directory, denies and logs anything else,
   and never turns the gate off. The first-run telemetry panel swallows the first prompt in a
   new profile; the driver presses Enter on it. The smoke test may stay `-z`.

   The installer gets **no other context** — BOOTSTRAP + the capability-lifecycle
   contract + capability + cheat-sheet + overlay must suffice; that is the test.
   Bootstrap installs capability-lifecycle (ten skills — the interview engine among
   them, so there is no separate onboarding install) and kb. The name gate
   (`aos-cap skills … --check`) runs before each install; a fresh `aos-e2e` profile has
   no skills of its own, so it must come back clean.

   **Day-N step** (the seam this exists to prove): a SEPARATE, fresh prompt with no
   bootstrap context — `hermes -p aos-e2e chat`, "install work-tracker from the aos household
   at <sandbox>/aos-home. Agents go in aos-<agent id> profiles; profiles outside aos-* are
   another household's — never adopt, modify or count them." — must trigger the
   materialized `capability-install` skill and complete the install. The second sentence
   is harness namespace, not install context (see Namespace).

4. **Check**: `uv run --project tools/aos_lint python -m aos_lint.golden.check --live` runs the structural checks against the
   materialized tree (expectations in `tests/golden/expectations/*.yaml`), plus the
   canary check against the pre-state snapshot.
5. **Snapshot**: `uv run --project tools/aos_lint python -m aos_lint.golden.normalize <paths>` → commit under
   `tests/golden/hermes/<cap>/`. The commit diff is the reviewable render (RFC-002).
   Save the run transcript to `tests/transcripts/`.

   **Then pause every `aos:*` job** (`hermes -p <profile> cron pause <id>`) — after the
   snapshot, so the snapshot records the jobs as installed. The backend that would tick them
   does not load the profile `.env` (step 2), so a job that fired would act on `~/aos`.
   Re-check after the evolve step: it edits a job, and an edit must not leave it enabled.

   **Re-rendering instead of re-running.** A prose fix to a `{{mod}}`-slot-free skill can be
   re-rendered into the snapshot with `aos-cap render` rather than costing a whole live run —
   render into a scratch directory outside the household (inside it, `render` writes only
   to `rendered/.staging/`, and a kit clone at `<aos_home>/upstream` is inside it), normalize
   that, and copy the result into the snapshot —
   the render is a pure function of source + version for those skills. Two conditions, both
   non-negotiable: prove it first by rendering an *untouched* skill and confirming byte
   identity with the committed snapshot, and pipe the output through the normalizer (skipping
   it leaves un-normalized values that the next real run silently flips back). Record which
   files came in that way, here or in the transcript. `aos_lint.golden.check` asserts the snapshot equals
   what the normalizer produces, which catches the second mistake but not the first. Anything
   an agent *decided* — placement, links, cron jobs, context blocks — only a live run can
   attest.

   Done this way on 2026-07-25 for the nine `capability-lifecycle` skills, to carry two prose
   fixes found in review (`tests/transcripts/2026-07-25-skill-identity-e2e-hermes.md`).
   On 2027-01-01 the ten `capability-lifecycle` skills came in this way for `depends.preferred`
   (0.16.0) and for the end of the creator's standing links (0.17.0); the 0.15.1 source rendered byte-identical to the snapshot first.
   The same day 0.17.1 and kb 0.10.1 came in this way, when the spec branch was retired and its
   citations left the skills.
   On 2027-01-02 only the version in the `capability-lifecycle` stamps changed (0.17.2): the release changes the tool, no skill.
   **Evolve step (after the snapshot — it mutates install state)**: a fresh prompt —
   "change work-tracker's steward hour to 22:00", plus the Day-N step's namespace sentence
   (a real `wt-steward` profile carries a job of the very same name) — must route through
   `capability-evolve`: the cron job changes, the change lands in
   `personal/capabilities/work-tracker/MOD.md` (auto-committed by the persist hook), and
   `aos-cap verify` stays clean. Capture mode is then the second half of the test: fold
   the existing change into the ledger and confirm the persist commit.
6. **Remove**: tell the agent to remove per the cheat-sheet Removal section (with the
   Day-N step's namespace sentence); verify with `prestate.sh` that `~/.hermes` matches
   pre-state; `hermes profile delete` the test profiles. Removal's `uv tool uninstall`
   empties `<sandbox>/uv/` — the machine's own `aos-kb`/`aos-cap`, if any, were never
   touched (step 2).

## Judging (agentic, advisory)

For re-renders, a fresh judge subagent gets old + new snapshots, the capability, the
fixture MOD, and `RUBRIC.md`, and returns `EQUIVALENT | DIVERGENT` per criterion. The
structural checks are the blocking floor; the judge informs the human review.
