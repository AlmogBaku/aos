# `aos-cap` contract coverage

The index of what `tests/tool/test_cap.py` guards, written **before** the suite was
rebuilt on `typer.testing.CliRunner` so a from-scratch rewrite could be diffed against it
mechanically rather than trusted:

```bash
grep -o '^- \[ \] test_\w*' tests/tool/COVERAGE-cap.md | sed 's/^- \[ \] //' | sort > /tmp/want.txt
grep -o '    def test_\w*' tests/tool/test_cap.py | sed 's/.*def //' | sort > /tmp/have.txt
comm -23 /tmp/want.txt /tmp/have.txt        # must print nothing
```

Rows began as the pre-rewrite suite's **81** tests: 40 happy-path (exit 0 only) and 41 that
pin a non-zero exit. Per code: **1** generic → 8 · **12** manifest invalid → 10 · **13**
drift → 3 · **14** no such entry → 3 · **15** no home → 4 · **16** artifact missing → 4 ·
**17** name collision → 9. Sections added since carry their own counts — the console-script
smoke tests the rewrite added, the **18** name-slot family, and `uses` with its **19**
one-owner-per-link exit — so the file stays a complete index of the suite.

Rows tagged **PIN** are regression pins for real bugs that shipped. Their one-line "why"
is the point of the row — a rewrite that drops one re-opens the bug, and a rewrite that
keeps the assertion but loses the reason invites a later reader to "simplify" it away.

## The surface: 14 verbs + `--version`

| verb | promises | exits |
|---|---|---|
| `manifest <dir>` | parse + validate a `CAPABILITY.md` (§2.2) and the package's skills and agents (found by presence), emit the frontmatter plus the derived `skills`, `agents`, `uses`, `mcps` and `requires` as JSON on stdout | 0, 12 |
| `mcps <dir>` | every MCP server the package declares or references: name, agents, url or command, source; `--json` | 0, 12 |
| `skills <dir>` | every skill's **installed** name (`<prefix><id>`, entry skill verbatim) and the agents it is placed for, then the `uses` rows; `--json` adds the prefix; `--check` **is** the collision gate and names the sources it consulted | 0, 12, 15, 17, 1 |
| `agents <dir>` | every agent's **installed** name (`<skill_prefix><agent-id>`, from `agents/<agent>/AGENTS.md`); `--json` adds the prefix; `--check` is the same single-owner gate over the agent namespace, against **two** of three sources — and names the third it cannot reach | 0, 12, 15, 17 |
| `render <dir> <skill> --out` · `render <dir> --agent <agent> --out` | copy the skill (root or agent-private) to `<out>/<installed-name>/`, rewrite `name`, stamp `metadata.aos.origin`; or copy the agent folder minus its `skills/` to `<out>/<agent>/`, unstamped; either way resolve the `{{skill:}}`/`{{agent:}}` name slots and, with `--harness` or a recorded harness, the `{{tool:}}` slots; mechanical + idempotent | 0, 1, 12, 14, 18, 20, 24 |
| `harness set <runtime>` · `harness show` | write / print `<aos_home>/.aos/harness.yml` `{harness, sheet, cli}` | 0, 1, 15, 20 |
| `home` | print the resolved household root | 0, 15 |
| `init` | create an empty `<aos_home>/.aos/installs.lock.yaml`; the one verb that may find no `.aos/` | 0, 1, 15 |
| `record <cap> --version` | write one capability's entry: artifact sha256s, link targets (own `--link <agent>=<path>`, used `--uses-link <agent>=<path>`), source root, jobs, config keys, env-var names, scripts; refuses a link another entry records | 0, 1, 15, 16, 19 |
| `rehash <cap>` | re-hash the recorded artifacts in place after an approved evolve | 0, 14, 15, 16 |
| `verify [<cap>]` | re-hash artifacts and re-read links (own and used) against disk | 0, 13, 14, 15 |
| `show <cap> [--agent A]` | print one entry as JSON; `--agent` keeps only that agent's links | 0, 14, 15 |
| `list` | installed capabilities + versions + counts | 0, 15 |
| `remove <cap>` | drop one entry (after the removal walk) | 0, 14, 15 |
| `--version` | `aos-cap <version>`, eager, before subcommand dispatch | 0 |

Global, and it goes **before** the verb: `--home` (else `$AOS_HOME`, else `~/aos` — never
searched for, from the cwd or anywhere else). `init` alone refuses the default and wants the
household named; `skills`/`agents --check` read a `~/aos` with no `.aos/` as "no household
resolved", while an explicit home with no `.aos/` is exit 15 for every verb.

## `manifest` — 10

Happy path: a valid package prints its frontmatter as JSON with `id` and `version` intact.

- [ ] test_manifest_valid_prints_json — 0; JSON on stdout, `id` + `version` round-trip
- [ ] test_manifest_x_fields_allowed — 0; `x-*` is the third-party namespace in **our** schema
- [ ] test_manifest_accepts_all_shipped_capabilities — 0; drift guard: the tool must accept every in-repo `CAPABILITY.md` the tier-1 lint accepts
- [ ] test_depends_resolves_across_the_two_household_roots — **PIN**; 0; the check was `cap_dir.parent / dep`, the sibling root only, so a `personal/` capability depending on an `upstream/` one failed validation on a **correct** declaration. One resolver (`names.resolve_capability`) now serves this and slot resolution, so the two cannot disagree about where a capability lives
- [ ] test_manifest_unknown_key_rejected — 12; rule of two: an undeclared key is an error, and the message names it
- [ ] test_manifest_bad_version_rejected — 12; version must be MAJOR.MINOR.PATCH
- [ ] test_manifest_cron_and_depends_rules — 12; one invocation reports **all** four problems (missing dependency, cron job `id`, `prompt_ref` for the agent form, required `degraded`) — an installer fixing a manifest wants every error at once, not the first
- [ ] test_manifest_cron_entry_needs_expr — 12; a `cron` entry's expression field is `expr` (ALM-51: `cron` is the aos term)
- [ ] test_manifest_malformed_shapes_exit_12 — 12; `depends:`/`cron:` of the wrong YAML *shape* is a clean error, never a traceback
- [ ] test_manifest_scalar_frontmatter_exit_12 — 12; frontmatter that is a scalar, not a mapping, likewise

## `skills` — the installed name and the collision gate — 30

Happy path: one `id\tinstalled_name\tagents` row per skill found, then one `<cap>/<skill>\t<installed_name>\t<agents>` row per `uses` grant; `--check` adds
`clean: N skill names unclaimed` plus a `checked:` line per source consulted.

### the naming algorithm (§2.5) — 7

- [ ] test_prefix_defaults_to_capability_id — 0; absent `skill_prefix` means `<id>-`
- [ ] test_declared_prefix_wins — 0
- [ ] test_entry_skill_installs_verbatim — 0; the skill named after its capability is never prefixed
- [ ] test_already_prefixed_id_is_not_double_prefixed — 0
- [ ] test_empty_prefix_falls_back_to_default — 0; `skill_prefix: ""` is absent, not a format error
- [ ] test_json_reports_prefix_and_rows — 0; `--json` carries `skill_prefix` + ordered `installed_name`s
- [ ] test_relative_capability_dir_works — 0; `aos-cap skills .` from inside the package — the contract's commands are written with `<cap-dir>` paths, so a relative one must not break the `id == dirname` check

### name validation, against the INSTALLED name — 4

- [ ] test_malformed_prefix_rejected — 12; `Demo_` is not `[a-z0-9-]`
- [ ] test_prefix_without_trailing_hyphen_rejected — 12
- [ ] test_over_long_installed_name_rejected — 12; an id that fits alone can exceed the Agent Skills max 64 **once prefixed** — the shipped identity carries the limit
- [ ] test_reserved_word_in_installed_name_rejected — 12; `claude`/`anthropic` are reserved

### the gate says no — exit 17 — 8

- [ ] test_collision_with_another_household_capability — 17; another capability in `personal/` already claims the name
- [ ] test_collision_inside_one_capability — 17; the entry skill's name reached a second time through the prefix ("...in itself")
- [ ] test_collision_with_a_lockfile_link — 17; a lockfile link attributes the name to another install
- [ ] test_collision_with_a_skill_already_in_the_harness — 17
- [ ] test_flat_harness_skill_file_also_collides — 17; a flat `skills/<name>.md` form is a claim too (every sheet today, HKUDS/nanobot included, is folder-only; this guards a harness that is not)
- [ ] test_a_skill_merely_MENTIONING_the_origin_key_is_not_claimed_as_ours — **PIN**; 17; the gate used to test `ORIGIN_KEY in text` — a **substring** — so a stranger's skill whose *prose* discussed `metadata.aos.origin` read as aos-installed, and the install overwrote it instead of stopping. Provenance is read as structured frontmatter or it does not claim the entry
- [ ] test_collision_found_when_cwd_is_outside_the_household — **PIN**; 17; on a real machine the agent's cwd is the harness workspace and no documented invocation passes `--home`. Resolving the household from cwd alone made `--check` skip the household + lockfile sources and still print "clean" — a silent no-op in the gate. The household is `~/aos` by default, so the gate checks it whatever the cwd
- [ ] test_another_capabilitys_flat_form_link_still_collides — **PIN**; 17; the mirror of the flat-form exemption below: a `.md` link owned by someone **else** is still a claim, so all three comparison sites have to agree on stems

### the gate says yes, for the right reason — 10

- [ ] test_clean_check_reports_unclaimed — 0; the clean report counts the names it cleared
- [ ] test_reinstall_over_our_own_links_is_clean — 0; a re-install is not a collision with itself
- [ ] test_non_skill_link_is_not_a_skill_name — 0; a linked *script*'s basename is not a skill name
- [ ] test_malformed_neighbour_does_not_block_the_check — 0; a broken `CAPABILITY.md` next door must not abort an unrelated install
- [ ] test_readme_in_a_flat_skills_dir_is_not_a_skill — 0; `README.md` in a flat skills dir is documentation
- [ ] test_reinstall_over_our_own_flat_form_link_is_clean — 0; a flat-form harness records a link whose basename carries `.md`, and it still has to match our own exemption (`.stem`, not `.name`)
- [ ] test_lost_lockfile_does_not_block_reinstall — **PIN**; 0; `.aos/` is machine-local and gitignored. A gate that trusted it alone saw our own installed skills as strangers and refused **every** re-install — turning a recoverable state into a stuck one. Provenance answers when the lockfile cannot
- [ ] test_a_stranger_still_blocks_when_the_lockfile_is_lost — **PIN**; 17; the other half of that fallback: provenance exempts our renders, not every name in the directory
- [ ] test_clean_report_names_the_sources_it_could_not_check — **PIN**; 0; a skipped source must never be indistinguishable from an empty one, so the report says `NO HOUSEHOLD RESOLVED` / `NO --harness-skills GIVEN` in as many words
- [ ] test_a_dot_aos_without_capability_roots_is_not_a_household — **PIN**; 0; a `.aos/` is not proof of a household — `~/aos/.aos/` exists as soon as `aos-cap init` has run, before anything is cloned beside it — so checking a kit clone claimed it checked a household holding zero capabilities. A root with no `upstream/`/`personal/` capabilities is reported as NOT checked
- [ ] test_clean_report_names_the_sources_it_did_check — 0; and names the household + the harness dir count when it did

### bad input — 1

- [ ] test_bad_harness_skills_arg_is_a_generic_error — 1; `--harness-skills` pointing at a non-directory

## `agents` — the agent namespace and its gate — 11

Happy path: one `id\tinstalled_name` row per `agents/<agent>/AGENTS.md`; `--check` adds
`clean: N agent names unclaimed` plus a `checked:` line per source — including the one it
cannot reach. Skills had a full identity mechanism and agents had none, while
`agents/archiver/` claimed the bare name `archiver` in the user's harness; the
test-only convention of hand-prefixing `tests/golden/PROTOCOL.md`'s profiles
(`aos-archiver`, `aos-steward`) was the evidence the contract was missing rather than unused.
The gate shares `_household_claims` + `_name_collisions` with the skills gate, so the two
cannot drift on what "already claimed" means.

### the naming algorithm — 4

- [ ] test_agent_installed_name_takes_the_capability_prefix — 0; `archiver` under `kb-` → `kb-archiver`, the same computation skills get and the same reason (one flat per-harness namespace)
- [ ] test_agent_prefix_defaults_to_the_capability_id — 0; no `skill_prefix` → `<id>-`, and no `agent_prefix` field exists: §2.2's rule of two, and no in-repo capability wants divergent prefixes
- [ ] test_a_capability_with_no_agents_is_clean — 0; most capabilities ship none, so an absent `agents/` prints nothing and exits 0 — never an error
- [ ] test_agent_json_reports_the_mapping — 0; `--json` carries the capability, the prefix, and ordered `id`→`installed_name`

### the gate says yes — 2

- [ ] test_agent_check_clean_reports_unclaimed — 0; the clean report counts the names it cleared
- [ ] test_agent_check_names_the_source_it_could_not_check — **PIN**; 0; `--harness-agents` enumeration is deferred (a different listing command in each of the five cheat-sheets, for a source no shipped capability collides on) — so the report must say `NO --harness-agents SUPPORTED YET` in as many words. `names.py`'s own rule: a skipped source must never be indistinguishable from an empty one

### exit 17 — 3

- [ ] test_agent_collision_with_another_household_capability — 17; another capability's agent already claims the name, and the report names the owner
- [ ] test_agent_collision_with_a_lockfile_link — 17; a recorded link attributes the name to another install — the second of the two sources this gate reads
- [ ] test_agent_collision_inside_one_capability — 17; `archiver` + `kb-archiver` under `kb-` compute one name ("...in itself"), the agent mirror of the skills case

### name validation, against the INSTALLED name — 2

- [ ] test_over_long_agent_installed_name_rejected — 12; an agent name too long is as fatal as a skill's — the harness writes it as a directory or a filename
- [ ] test_reserved_word_in_agent_installed_name_rejected — 12; `claude`/`anthropic` are reserved in the agent namespace too. `validated_manifest` checked skill names against `name_errors()` and nothing checked agents

## `render` — 21 · name slots — 19

Happy path: a skill's folder lands at `<out>/<installed-name>/`, `name:` rewritten to the
installed name, `metadata.aos.origin` stamped `<cap>@<version>`, bundled `reference/`
carried, `{{mod: …}}` slots untouched.

- [ ] test_render_lands_under_the_installed_name — 0; incl. the origin stamp read as YAML, never as a substring
- [ ] test_render_carries_bundled_assets — 0; the sibling `reference/` travels with the render
- [ ] test_render_preserves_mod_slots — 0; render is mechanical: it never resolves overlay slots
- [ ] test_render_is_idempotent — 0; `--force` twice produces byte-identical output
- [ ] test_render_never_inherits_a_stale_origin_tag — 0; a source carrying somebody else's origin is re-stamped, not trusted
- [ ] test_render_merges_the_stamp_into_an_existing_metadata_block — **PIN**; 0; `metadata` is the Agent Skills spec's **own** extension hatch, so `metadata.<harness>.*` is legitimate sibling data. The old line-based writer appended a top-level key and could not see a sibling at all — the stamp must merge, never clobber
- [ ] test_render_refuses_to_clobber_without_force — 1; and the message names `--force`
- [ ] test_render_destination_that_is_a_file_errors_cleanly — 1; no traceback
- [ ] test_render_destination_that_is_a_symlink_errors_cleanly — 1; a link where the render belongs is someone else's artifact — never `rmtree`d **through**
- [ ] test_render_into_the_packages_own_skills_dir_is_refused — **PIN**; 1; the destructive case, and not a corner one: a capability written by `capability-build`/`capability-import` lives in `personal/capabilities/<id>/`, which is exactly where install and upgrade said to render before 0.7.0 — so `--out <pkg>/skills` fired on its **first** upgrade. For the entry skill dest == src, `rmtree` runs before `copytree`, and the user's hand-written skill plus its whole `reference/` tree is deleted before the copy dies on the source it just removed. Refuse before touching anything
- [ ] test_render_of_a_non_entry_skill_into_the_package_is_refused_too — **PIN**; 1; the second half of the same defect, which a narrower `dest == src` guard misses: `skills/sort` → `skills/democap-sort` destroys nothing but plants an on-disk skill nothing declares, so every later `manifest`/`skills`/`render` exits 12 and the install can no longer be upgraded or removed
- [ ] test_render_to_the_package_root_is_refused — **PIN**; 1; the mildest case (litter beside `CAPABILITY.md`), kept so the rule stays statable in one clause: `--out` lives outside the package
- [ ] test_render_unknown_skill_errors — 14; a skill id the package does not ship
- [ ] test_render_finds_an_agent_private_skill — 0; `render <dir> tidy` finds `agents/<agent>/skills/tidy/` and lands it at the installed name, stamped
- [ ] test_render_agent_writes_the_agent_folder_without_its_skills — 0; `--agent` writes `<out>/<agent>/` (the agent id, not the installed name) with `AGENTS.md` and the job prompts, and no `skills/` subtree
- [ ] test_render_agent_resolves_slots_and_leaves_frontmatter_alone — 0; `{{skill:}}`/`{{agent:}}` resolve in `AGENTS.md` and in a job prompt, `{{mod:}}` survives, and the frontmatter is byte-untouched: no origin stamp, `x-*` kept
- [ ] test_render_agent_refuses_to_clobber_without_force — 1; same `--force` rule as a skill
- [ ] test_render_agent_with_a_dangling_slot_exits_18_and_leaves_nothing — 18; the agent render is removed like a skill's
- [ ] test_render_agent_into_the_package_is_refused — 1; `--out <pkg>/agents` would put the destination on the source; the source survives
- [ ] test_render_agent_out_inside_the_household_must_be_the_capabilitys_stage — 24, 0; the skill render's household guard applies unchanged
- [ ] test_render_needs_exactly_one_of_skill_or_agent — 1; neither, or both
- [ ] test_render_unknown_agent_errors — 14

## name slots — `{{skill:}}` / `{{agent:}}` at render — 19

The defect this section exists for: an installed name is **computed**
(`<skill_prefix><id>`), so prose that hardcodes one silently points at nothing the moment
the prefix changes. Two probes proved nothing caught it — renaming a `skill_prefix` and
corrupting a hardcoded name both left the lint at **0 errors**. Prose carries a slot, and
an unresolvable one is exit **18**.

### resolution — 7

- [ ] test_slot_resolves_an_own_capability_skill — 0; `{{skill: route}}` → `kb-route`, and no `{{skill:` survives
- [ ] test_agent_slot_takes_the_same_prefix_as_skills — 0; agents land in the same flat namespace, so they reuse the capability's `skill_prefix` — no second manifest field (§2.2's rule of two)
- [ ] test_cross_capability_slot_resolves_within_upstream — 0; `{{skill: kbc/capture}}` at the *target's* prefix, not the referrer's
- [ ] test_cross_capability_slot_resolves_from_personal_into_upstream — **PIN**; 0; the two-root case. The lookup was `cap_dir.parent` — the SIBLING root only — so a capability in `personal/` naming one in `upstream/` failed on a **correct** reference. That is every capability `capability-build` writes
- [ ] test_entry_skill_slot_is_never_double_prefixed — 0; `{{skill: <cap-id>}}` keeps the bare id, the same rule `installed_name` already holds
- [ ] test_slots_in_reference_files_are_resolved_too — 0; depth lives in a sibling `reference/`, so substituting only SKILL.md would miss most prose that names a skill
- [ ] test_mod_slots_still_survive_the_slot_pass — 0; the two halves of replacement are different by design: `{{mod:}}` is left intact by contract, a dangling name slot is a hard failure

### the escape guard — 4

- [ ] test_escaped_skill_slot_renders_as_a_literal — **PIN**; 0; `capability-lifecycle` documents the very syntax it is rendered by, so without an escape, installing it corrupts its own naming reference. An unescaped slot in the same file still resolves — the guard is per-slot, not a per-file mode
- [ ] test_escaped_agent_slot_renders_as_a_literal — 0
- [ ] test_escaped_mod_slot_renders_as_a_literal — 0; one escape rule for **every** slot type, so the rule is one sentence an author can hold
- [ ] test_an_escaped_slot_naming_nothing_is_not_an_error — 0; the point of an example is that it names a placeholder — validating escaped slots would make every documented sample dangling

### exit 18 — 8

- [ ] test_unknown_skill_id_in_a_slot_exits_18 — 18; names the slot **and** what is declared
- [ ] test_unknown_agent_id_in_a_slot_exits_18 — 18
- [ ] test_unknown_capability_in_a_slot_exits_18 — 18
- [ ] test_a_shadowed_capability_in_a_slot_resolves_in_the_same_root_first — 0; an id in both roots is not an error: the referencing capability's own root answers first
- [ ] test_a_private_skill_id_resolves_in_a_slot — 0; `{{skill: <id>}}` resolves against every skill found, root or agent-private
- [ ] test_a_mod_only_personal_directory_is_not_a_shadow — 0; the contract's own caveat: `personal/capabilities/<id>/` is the mirrored **overlay** path and exists for every onboarded capability. Only a dir holding a `CAPABILITY.md` is a package, or a shadow fires on every ordinary install
- [ ] test_a_bare_clone_resolves_siblings_not_a_household_above_it — 0; the household is derived by ANCHORING (the ancestor whose `upstream/`/`personal/` the package is inside), never by finding a marker: `.aos/` sits at `~/` on any machine that has ever installed aos, so a marker search would make a bare kit clone resolve references into the user's real `personal/`
- [ ] test_a_failed_slot_pass_leaves_no_partial_render — 18; the copy already landed when the pass runs, and a half-substituted skill reads as complete to the next step (the diff gate, the symlink) — so the failure is total

## the lockfile — `init record rehash verify show list remove` — 24

Happy path: `init` writes `version: 1` + `installs:`; `record` reports
`N artifacts, N links, N cron jobs`; `verify` prints `clean: N entries verified`.

### `init` — 4

- [ ] test_init_creates_empty_lockfile — 0
- [ ] test_init_creates_aos_dir_on_fresh_clone — 0; `init` is the one verb that may find no `.aos/` — it creates it
- [ ] test_init_over_existing_lockfile_errors — 1; "already exists"
- [ ] test_init_requires_explicit_clone — 15; `init` creates state, so the household must be named (`--home`/`AOS_HOME`) — never defaulted to `~/aos`, even when one is there

### `record` — 11

- [ ] test_record_then_show — 0; version, two artifacts with sha256s, a job, a config key
- [ ] test_record_resolves_relative_paths — 0; a relative `--artifact` is stored absolute, so `verify` from a different cwd still passes
- [ ] test_record_env_lines_and_scripts_roundtrip — 0; env var **names** (never values) and scripts
- [ ] test_record_link_and_verify_clean — 0; the link's target is read from the link itself and recorded with its agent
- [ ] test_link_value_without_agent_is_a_usage_error — 1; `--link`/`--uses-link` values with no `=`, an empty agent, or `/` in the agent are refused and the message shows `<agent>=<path>`
- [ ] test_link_path_is_everything_after_the_first_equals — 0; the agent is split at the first `=`; the entry records `{target, agent}` per link path
- [ ] test_source_root_defaults_and_records — 0; defaults to `upstream`, records `personal`
- [ ] test_relative_and_absolute_links_compare_equal — **PIN**; 0; link targets are compared absolute + lexically normalized, deliberately **not** `resolve()`d: the relative spelling of one destination must not read as drift, and neither must a household under a symlinked path
- [ ] test_record_missing_artifact_clean_error — 16; names the path, no traceback
- [ ] test_record_link_on_regular_file_errors — 16; "not a symlink"
- [ ] test_symlink_as_artifact_rejected — 16; hashing through a link would silently record the target's identity — the message points at `--link`

### `rehash` — 2

- [ ] test_rehash_refreshes_only_hashes — 0; artifacts re-hashed, jobs/keys untouched
- [ ] test_rehash_refuses_to_empty_an_entry — **PIN**; 16; when every recorded artifact is gone that is a broken install, not a rehash. Emptying the entry would make the next `verify` report clean — the entry is left intact instead

### `verify` — 4

- [ ] test_verify_clean_and_drift — 0 then 13; a mutated artifact is named
- [ ] test_verify_flags_missing_and_retargeted_link — 13; `MISSING LINK` then `RELINKED`
- [ ] test_verify_flags_dangling_link — 13; the link exists, its target does not
- [ ] test_verify_unknown_capability — 14

### `show` / `list` / `remove` — 3

- [ ] test_show_unknown_capability — 14
- [ ] test_show_agent_filters_links_and_uses_links — 0; `--agent` keeps only that agent's `links` and `uses_links`; an agent with none prints empty mappings
- [ ] test_list_and_remove — 0; `list` shows name + version, `remove` drops the entry

## MCP servers — `mcps:`, the `mcps` verb, `{{tool:}}` slots — 40

Declarations (§2.2), the derived rows `manifest` and `mcps` print, and the `{{tool: <server>/<tool>}}` slot, resolved from the harness cheat-sheet's `mapping.mcp` (`--harness`, else the recorded harness; exit 20 if none, 18 on a dangling server or a sheet with no `tool_name`).

- [ ] test_a_url_server_is_valid — 0; `url` + `headers` + `auth: oauth`; `${VAR}`, `{{mod:}}` stay text
- [ ] test_a_command_server_is_valid — 0; `command` + `args` + `env`; `<aos_home>` stays text
- [ ] test_both_or_neither_of_url_and_command_is_rejected — 12
- [ ] test_an_unknown_key_is_rejected — 12
- [ ] test_args_and_env_need_command_and_headers_and_auth_need_url — 12; each key only with its transport
- [ ] test_value_types_are_checked — 12; `args` list of strings, `env`/`headers` string maps, `url` a string
- [ ] test_a_bad_server_name_is_rejected — 12
- [ ] test_an_underscore_in_a_server_name_is_accepted — 0; a harness config key may hold one, and a rename would change that key
- [ ] test_a_bad_auth_value_is_rejected — 12; only `oauth`
- [ ] test_a_definition_that_is_neither_mapping_nor_reference_is_rejected — 12
- [ ] test_an_agent_level_server_is_validated_too — 12; the message names the agent file
- [ ] test_a_reference_resolves_to_the_providers_definition — 0; row carries the provider definition and `source`; the provider joins `requires`
- [ ] test_a_reference_may_be_filed_under_another_local_name — 0
- [ ] test_an_unresolvable_reference_is_rejected — 12
- [ ] test_a_reference_to_a_server_the_provider_does_not_declare_is_rejected — 12
- [ ] test_a_reference_to_an_agent_level_server_is_rejected — 12; only manifest-level servers are referable
- [ ] test_a_reference_to_the_own_capability_is_rejected — 12
- [ ] test_a_reference_must_be_capability_slash_server — 12
- [ ] test_conflicting_definitions_for_one_name_are_rejected — 12; manifest vs agent, and agent vs agent
- [ ] test_an_identical_declaration_repeated_is_merged — 0; `agents` is `main` first, then sorted
- [ ] test_agent_level_servers_go_to_that_agent_only — 0
- [ ] test_a_reference_repeated_on_agents_is_merged_and_requires_once — 0
- [ ] test_no_mcps_gives_an_empty_list — 0
- [ ] test_the_mcps_verb_prints_one_tab_separated_line_per_row — 0; `name<TAB>agents<TAB>url-or-command<TAB>source`
- [ ] test_the_mcps_verb_json — 0
- [ ] test_the_mcps_verb_rejects_an_invalid_manifest — 12
- [ ] test_the_tool_slot_resolves_with_harness_and_sanitizes_both_parts — 0; `--harness hermes`: `docs-search/find-page` -> `mcp__docs_search__find_page`
- [ ] test_the_tool_slot_without_sanitize_keeps_the_names — 0
- [ ] test_the_tool_slot_accepts_an_underscore_in_the_server_name — 0
- [ ] test_the_tool_slot_uses_the_recorded_harness — 0
- [ ] test_the_recorded_harness_falls_back_to_the_kit_sheet — 0; the recorded `sheet` is missing
- [ ] test_the_harness_option_wins_over_the_record — 0
- [ ] test_a_bare_kit_clone_serves_the_sheet_beside_the_capability — 0; no household: the kit the capability sits in
- [ ] test_an_escaped_tool_slot_stays_literal_and_is_not_validated — 0; one escape rule for every slot type
- [ ] test_an_escaped_tool_slot_alone_needs_no_harness — 0
- [ ] test_a_tool_slot_naming_an_undeclared_server_exits_18 — 18; nothing left behind
- [ ] test_a_referenced_server_is_a_declared_server — 0
- [ ] test_a_tool_slot_with_no_harness_known_exits_20 — 20; with and without a household
- [ ] test_a_sheet_without_tool_name_exits_18_naming_the_sheet — 18
- [ ] test_an_unknown_harness_has_no_sheet_and_exits_20 — 20
- [ ] test_an_agent_render_resolves_the_tool_slot — 0; `render --agent`
- [ ] test_a_render_with_no_tool_slot_needs_no_harness — 0; renders exactly as before, and never reads the sheet

## the household — 6

`run()` hands every call a fresh empty HOME and pops `AOS_HOME`, so no test can resolve the
developer's real `~/aos`; the tests below set HOME on purpose.

- [ ] test_home_verb_prints_resolved_root — 0 + 15; the resolved root on stdout, exit 15 where none resolves
- [ ] test_the_default_is_tilde_aos_never_a_dot_aos_above_cwd — **PIN**; 0; the household was the first `.aos/` found walking up from the cwd, so any project folder carrying one became the household for every verb run beneath it. With a stray `.aos/` above the cwd, `home` prints `~/aos`
- [ ] test_env_override_wins_over_the_default — 0; `$AOS_HOME` beats `~/aos`
- [ ] test_no_clone_found_errors — 15; `~/aos` with no `.aos/`, and the message names the path it looked at
- [ ] test_explicit_home_without_state_dir_errors — 15; an explicit `--home` with no `.aos/` is an error, not a fresh start (only `init` may create it)
- [ ] test_aos_home_without_dot_aos_exits_15_for_strict_and_soft_verbs — **PIN**; 15; the collision gate skipped an `$AOS_HOME` with no `.aos/` silently and went looking elsewhere, so it could report "clean" against a household nobody named. An explicit home is never a fallthrough: `list` and `skills --check` both exit 15

## tool identity — 3

- [ ] test_the_command_is_aos_cap — 0; `--version` prints `aos-cap <version>`, read from `CAPABILITY.md` rather than pinned
- [ ] test_pyproject_version_tracks_the_capability — **PIN**; the comment in `pyproject.toml` says it tracks the capability version and nothing enforced it, so it silently fell a patch behind during the `aos-lock` → `aos-cap` rename (0.3.4 vs 0.3.5), with no `--version` verb to notice
- [ ] test_the_old_command_name_is_gone — `name`/`[project.scripts]` say `aos-cap`; the old name is spelled defensively (`"aos" + "-lock"`) so a `sed` sweep cannot rewrite the assertion into passing against itself

## added by the rewrite — 2

In-process `CliRunner` never resolves `[project.scripts]` and never crosses a process
boundary, so the one thing it structurally cannot prove gets its own subprocess class
(mirroring `test_kb.py`'s `InstalledScriptSmokeTest`).

- [ ] test_the_installed_script_runs_and_reports_its_version — 0; the real `aos-cap` console script
- [ ] test_the_installed_script_completes_a_real_verb_end_to_end — 0; `init` then `list` through a real process

## the 0.5 package format — skills and agents by presence — 30

Nothing is declared: `skills/<id>/SKILL.md` and `agents/<agent>/skills/<id>/SKILL.md` are
skills, `agents/<agent>/AGENTS.md` is an agent. An agent's `skills:` list holds string
references; placement is derived.

### manifest keys — 2

- [ ] test_skills_and_uses_keys_are_unknown — 12; both fail as plain unknown keys, with no special message
- [ ] test_mcps_must_be_a_mapping — 12, 0; nothing deeper is validated

### skills by presence — 5

- [ ] test_root_and_agent_private_skills_are_discovered — 0; rows carry the skill dir `path`
- [ ] test_a_skill_id_shipped_twice_names_both_paths — 12; ids are unique across the whole package
- [ ] test_a_skill_id_in_two_agent_folders_is_rejected — 12
- [ ] test_a_private_skill_id_must_be_a_valid_name — 12
- [ ] test_a_private_skills_installed_name_is_gated — 12; the Agent Skills limits bind private skills too

### agents by presence — 8

- [ ] test_agent_folder_is_discovered_with_its_wiring — 0; the manifest JSON agent row carries `model_class`, `tools`, `workspace`, `mcps`; `x-*` allowed
- [ ] test_an_agent_folder_without_agents_md_is_rejected — 12
- [ ] test_a_stray_agent_yaml_is_rejected — 12; the message says an agent is `agents/<name>/AGENTS.md`
- [ ] test_a_name_key_in_agents_md_is_rejected — 12; the folder name is the id
- [ ] test_an_empty_agent_body_is_rejected — 12; the body is the system prompt
- [ ] test_agent_mcps_must_be_a_mapping — 12
- [ ] test_agent_installed_name_is_computed_from_the_folder — 0; `<prefix><folder>`, never double-prefixed
- [ ] test_cron_and_zone_owner_agents_are_agent_folders — 0, 12; `cron[].agent` and `kb.zones[].owner_agent` name `main` or a discovered folder

### an agent's `skills:` references — 8

- [ ] test_a_one_segment_reference_grants_a_root_skill — 0
- [ ] test_one_segment_naming_an_own_private_skill_is_rejected — 12; private skills need no line
- [ ] test_one_segment_naming_another_agents_private_skill_is_rejected — 12
- [ ] test_one_segment_naming_nothing_is_rejected — 12
- [ ] test_two_segments_name_another_capabilitys_root_skill — 0; a `uses` row and `requires`
- [ ] test_two_segments_need_a_resolvable_capability_and_an_on_disk_root_skill — 12; also refuses the package's own id
- [ ] test_unsupported_reference_forms_are_rejected — 12; three segments, a path, a mapping, a duplicate
- [ ] test_uses_rows_group_agents_per_provider_skill — 0; one row per (capability, skill), agents sorted

### placement — 3

- [ ] test_placement_has_no_used_by — 0; root skill agents = `main` + granted agents, private = its agent, and `used_by` appears nowhere
- [ ] test_skills_verb_prints_placement_then_uses — 0; text and `--json`
- [ ] test_skills_check_gates_private_skills_too — 17

### capability lookup — 4

- [ ] test_a_lockfile_entry_decides_the_root — 0; the recorded `source_root` wins
- [ ] test_the_referencing_capabilitys_own_root_comes_first — 0
- [ ] test_personal_then_upstream_when_the_own_root_lacks_it — 0
- [ ] test_an_id_in_both_roots_is_not_a_manifest_error — 0

## `uses` — consumer-side composition (RFC-009 option 2) — 13

A consumer's agent loads a root skill another capability ships, named `<capability>/<skill>`
in its `AGENTS.md` `skills:` list. The installer links the provider's render into the
consumer's agent and records it under the **consumer** (`uses_links`). The incident behind
the section: a provider's upgrade re-derived its links from its own placement and moved a
consumer's link away; the consumer's jobs failed silently for two weeks.

- [ ] test_valid_grant_carries_the_providers_installed_name — 0; consumer in `personal/`, provider in `upstream/`; the row's `installed_name` uses the **provider's** prefix
- [ ] test_requires_unions_depends_and_referenced_capabilities — 0; `requires` is the sorted union, and a referenced capability need not be in `depends.capabilities`
- [ ] test_a_capability_cannot_reference_itself_with_two_segments — 12; own skills take one segment
- [ ] test_skill_must_be_a_root_skill_of_the_provider — 12; absent, or private to a provider's agent, is the same refusal
- [ ] test_unknown_provider_is_exit_12 — 12; the capability must resolve
- [ ] test_uses_link_roundtrip_and_damage_is_drift — 0, 13; `--uses-link` lands in `uses_links`, not `links`; a removed one is `MISSING LINK`, the same label as an own link
- [ ] test_a_link_has_exactly_one_owner — **PIN**; 19; the incident's shape: recording a path another entry already holds is refused and the lockfile is byte-identical, in both directions
- [ ] test_rerecording_your_own_links_is_not_a_conflict — 0; the guard looks only at **other** entries
- [ ] test_one_path_cannot_be_both_kinds — 1; a link is an own skill or a used one, never both
- [ ] test_a_consumers_uses_link_is_not_a_name_claim — **PIN**; 0; `links` basenames are name claims, so a consumer holding the provider's skill there would make the provider's own `skills --check` report its own skill as taken
- [ ] test_remove_is_refused_while_another_entry_links_into_the_render — 27; another entry's `uses_links` target inside `rendered/<cap>` blocks `remove`, decided on the recorded path (the render is already gone), names the link, entry stays
- [ ] test_remove_proceeds_once_the_other_entry_drops_the_link — 27, 0, 14; re-recording the consumer without the link unblocks `remove`
- [ ] test_an_entrys_own_links_into_its_render_do_not_block_its_removal — 0; only OTHER entries' links count

## `harness` — the household's harness record and the one-sheet render (**20**)

`harness set <runtime>` writes `<aos_home>/.aos/harness.yml` `{harness, sheet, cli}`; `show` prints it.
`render` ships every `harness-*.md` and needs no record: one household can serve several harnesses.

- [ ] test_set_records_harness_sheet_and_absolute_cli — 0; `cli` is the absolute path `command -v` finds for the first word of the sheet's `mapping.session.open`
- [ ] test_set_without_the_cli_on_path_records_none_and_says_so — 0; `cli: null` and a note, never a guessed path
- [ ] test_set_rejects_a_bad_runtime_id — 1
- [ ] test_show_without_a_record_exits_20 — 20
- [ ] test_render_keeps_every_sheet_and_needs_no_record — 0; every sheet and reference file stays, with no `harness.yml`
- [ ] test_set_defaults_the_sheet_to_the_rendered_lifecycle_render — 0; with no `--sheet`, the installed sheet is the lifecycle's live render under `rendered/` (0.7.0), not `personal/`

## values, `adapt`, and swap's guard on edits — `values.py`, `mechanical.py`

- [ ] test_answers_and_the_home_path_are_filled — 0; string, list (`a, b`), boolean; `<aos_home>` absolute
- [ ] test_an_agent_file_is_filled_too — 0
- [ ] test_a_backslash_keeps_a_value_slot_literal — 0
- [ ] test_an_unanswered_or_secret_key_stays_and_is_named — 0; a `{store, key}` reference is never written into a render
- [ ] test_nothing_is_filled_under_templates — 0
- [ ] test_capability_lifecycle_reads_the_root_mod — 0
- [ ] test_a_marked_skill_says_adapt — 0
- [ ] test_mod_may_mark_a_skill_or_an_agent — 0
- [ ] test_mod_marking_an_unknown_unit_is_rejected — 12
- [ ] test_swap_accepts_an_untouched_render — 0
- [ ] test_swap_refuses_an_edit_to_an_unmarked_skill — 28; the live render is untouched
- [ ] test_swap_accepts_a_body_edit_in_an_adapted_skill — 0
- [ ] test_swap_refuses_frontmatter_script_and_file_changes_in_an_adapted_skill — 28 for each
- [ ] test_swap_refuses_a_unit_the_package_does_not_ship — 28
- [ ] test_an_unchanged_input_keeps_the_live_text_under_the_new_version — 0; the version stamp is not part of the input
- [ ] test_changed_source_mod_or_live_text_is_adapted_again — 0
- [ ] test_rehash_after_an_evolve_records_the_new_input — 0
- [ ] test_rehash_never_pairs_newer_source_with_the_live_text

## `adapt` and `link` — the harness call and the symlinks (capability-lifecycle 0.13.0)

- [ ] test_adapt_applies_the_edits_and_swap_accepts_them
- [ ] test_adapt_prints_what_the_model_left_out
- [ ] test_adapt_asks_with_the_statements_and_the_body_but_no_other_unit
- [ ] test_a_bad_edit_changes_nothing_and_exits_29_after_one_retry
- [ ] test_a_reply_without_edits_json_or_a_failing_harness_exits_29
- [ ] test_adapt_leaves_an_adapted_or_reused_unit_alone
- [ ] test_adapt_without_statements_asks_nothing
- [ ] test_adapt_needs_a_staged_render_and_a_harness_with_a_one_shot_call
- [ ] test_link_creates_every_placement_and_prints_the_record_flags
- [ ] test_link_gives_a_used_skill_to_the_agent_that_lists_it
- [ ] test_link_to_another_agent_moves_only_the_root_skills
- [ ] test_relinking_follows_the_agents_the_lockfile_names
- [ ] test_main_may_run_as_a_named_agent_and_a_relink_remembers
- [ ] test_a_new_root_skill_reaches_every_agent_that_holds_the_others
- [ ] test_a_dry_run_plans_for_an_agent_the_install_creates_later
- [ ] test_the_main_agent_needs_no_skills_folder_yet
- [ ] test_link_never_replaces_a_strangers_entry
- [ ] test_link_refuses_an_agent_that_does_not_exist
- [ ] test_an_adopted_agent_keeps_its_own_name
- [ ] test_a_place_the_sheet_cannot_name_is_left_to_the_installer

## `vendor` — skills from other repos (capability-lifecycle 0.14.0)

- [ ] test_a_repo_reference_is_a_vendored_row_and_no_dependency
- [ ] test_a_skill_brings_what_it_requires_to_every_agent_it_lands_on
- [ ] test_a_malformed_or_ambiguous_repo_reference_is_rejected
- [ ] test_stage_downloads_what_is_declared_and_swap_puts_it_live
- [ ] test_an_update_is_staged_and_a_discard_changes_nothing
- [ ] test_other_folders_under_vendor_are_left_alone
- [ ] test_a_failed_download_leaves_nothing_staged
- [ ] test_the_same_skill_name_from_another_repo_is_refused
- [ ] test_a_link_out_of_the_skill_is_refused
- [ ] test_swap_and_discard_with_nothing_staged_exit_22
- [ ] test_link_gives_the_agent_the_vendored_skill
- [ ] test_a_dry_run_plans_the_vendored_skill_still_in_staging
- [ ] test_relinking_keeps_a_vendored_skill_with_the_agent_that_got_the_capability
- [ ] test_a_required_skill_goes_only_to_the_agents_holding_the_skill_that_needs_it — **PIN**; 0; a third-party skill went to every agent holding any skill of the capability
- [ ] test_a_vendored_skill_not_downloaded_is_named_and_skipped
- [ ] test_two_capabilities_may_need_one_vendored_skill_on_one_agent
- [ ] test_remove_drops_an_unused_vendored_skill

## `vendor` — capabilities from other repos (capability-lifecycle 0.15.0)

- [ ] test_a_capability_is_staged_alone_and_swapped_live
- [ ] test_the_review_list_names_everything_that_acts
- [ ] test_it_brings_the_siblings_and_the_outside_capabilities_it_needs
- [ ] test_a_household_capability_declares_one_and_uses_it_by_its_id
- [ ] test_an_id_the_household_has_is_refused
- [ ] test_the_same_id_from_another_repo_is_refused
- [ ] test_a_repo_cloned_as_a_household_root_is_used_in_place
- [ ] test_a_link_out_of_the_capability_is_refused
- [ ] test_a_dependency_that_is_a_path_cannot_replace_other_capabilities
- [ ] test_a_missing_repo_ref_or_capability_leaves_nothing_staged
- [ ] test_an_update_is_staged_and_a_tag_or_commit_stays_put
- [ ] test_it_installs_like_any_other_and_its_names_are_claimed

## the rendered tree — `swap` `discard` and the staging guards (capability-lifecycle 0.7.0)

Every render lives at `<aos_home>/rendered/<id>/`; inside the household it is written only to
`rendered/.staging/<id>/` and put live only by `swap`. Exits 21–24, 26.

- [ ] test_swap_replaces_the_live_render_and_trashes_the_old_one — 0; the staged render is live, a link into `rendered/<id>` resolves to it, and the old render is in the OS trash, never `rmtree`d
- [ ] test_swap_on_a_first_install_only_moves_the_staged_render_in — 0; no live render, nothing trashed
- [ ] test_swap_puts_an_interrupted_swaps_old_render_back_live — **PIN**; 26; a crash between the two renames leaves the only copy of the old render in `.replaced/<id>`; the next swap restores it rather than trashing it, then succeeds on a rerun
- [ ] test_swap_trashes_a_finished_swaps_leftover_and_proceeds — 0; a `.replaced/<id>` beside a live render is a finished swap's debris
- [ ] test_swap_puts_the_old_render_back_when_the_second_rename_fails — **PIN**; 1; the in-call rollback: a read-only `.staging/` makes the staged render unable to leave after the live one was moved aside — the old render is live again, `.replaced/` empty, nothing trashed (skipped as root)
- [ ] test_swap_refuses_staged_bytecode — 23; the gate hides `__pycache__`/`*.pyc`, so a staged `.pyc` would go live unreviewed
- [ ] test_render_leaves_bytecode_behind_and_creates_rendered_owner_only — 0; no bytecode copied into staging, and `rendered/` is created 0700 (renders carry baked MOD answers)
- [ ] test_swap_refuses_a_staged_file_naming_its_own_staging_path — 23; a baked `.staging/<id>` path would stop resolving once live
- [ ] test_swap_refuses_a_staged_tree_that_drops_a_linked_target — **PIN**; 23; a staged render without `adapters/` would leave a gate plugin's link dangling — the link still resolves after the refusal
- [ ] test_discard_trashes_the_staged_render_and_leaves_the_live_one — 0; the live render is byte-identical
- [ ] test_swap_and_discard_refuse_anything_but_a_capability_id — **PIN**; 21; `..` resolves `.staging/..` to `rendered/` itself — inside the tree, so a containment check passes it; the grammar does not. Nothing moves
- [ ] test_swap_and_discard_refuse_a_symlinked_staging_dir — 21; a symlinked `.staging/<id>` would move or trash what it points at
- [ ] test_swap_without_a_staged_render_exits_22 — 22
- [ ] test_render_into_staging_is_accepted — 0
- [ ] test_render_out_at_the_staging_root_is_refused_and_writes_nothing — 24; `--out rendered/.staging` (no `<id>/skills`) would land a mis-shaped stage at `.staging/<installed-name>/` that a first-install `swap` accepts
- [ ] test_render_into_another_capabilitys_staging_dir_is_refused — 24; the stage must be the rendered capability's own `.staging/<id>/`
- [ ] test_render_into_the_live_render_is_refused_and_writes_nothing — **PIN**; 24; `render --force` is `rmtree`-then-copy, so `--out rendered/<id>/skills` (or `.staging/../<id>`) would replace a live render with no gate and no trash
- [ ] test_render_through_a_symlinked_staging_dir_is_refused — 24; decided on the resolved path
- [ ] test_render_under_personal_is_refused — 24; `personal/` is source only
- [ ] test_record_and_rehash_refuse_a_staged_path — 24; a staged path is MISSING the moment `swap` runs
