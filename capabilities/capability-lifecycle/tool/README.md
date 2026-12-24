# aos-cap

Deterministic lifecycle bookkeeping (ARCHITECTURE §2.4 capability tool): CAPABILITY.md
parse/validate and the lockfile. **The lockfile is this tool's file — agents call verbs,
never read or write the YAML directly.**

```
uv tool install --from <aos_home>/upstream/capabilities/capability-lifecycle/tool aos-cap
# removal:  uv tool uninstall aos-cap
# zero-install one-off:
uvx --from <aos_home>/upstream/capabilities/capability-lifecycle/tool aos-cap --help
```

Verbs: `manifest <dir>` · `skills <dir> [--check] [--harness-skills DIR]× [--json]` ·
`agents <dir> [--check] [--json]` · `mcps <dir> [--json]` ·
`render <dir> <skill-id> --out DIR [--force] [--harness <runtime>]` · `init` ·
`record <cap> --version … --source-root upstream|personal|vendor --artifact …× --link <agent>=<path>× --uses-link <agent>=<path>× --job …× --config-key …× --env-line …× --script …×` ·
`rehash <cap>` (refresh recorded hashes in place) · `verify [<cap>]` · `show <cap> [--agent <agent>]` ·
`list` · `remove <cap>` · `harness set <runtime> [--source PATH] [--sheet PATH]` · `harness show` ·
`adapt <cap> [--harness <runtime>]` · `swap <cap>` · `discard <cap>` ·
`link <cap> [--agent <agent>] [--adopted <name>=<agent>]× [--harness <runtime>] [--dry-run]` ·
`vendor stage <owner>/<repo>/<capability>[@<tag>]|<dir>|--update` · `vendor swap` · `vendor discard` · `vendor list` · `vendor remove <skill>|<owner>/<repo>/<capability>`. Household discovery: `--home` > `$AOS_HOME` > `~/aos`. Exit codes: 0 ok · 1 generic (init over an existing lockfile) · 12 manifest
invalid · 13 drift · 14 no such entry · 15 no home · 16 artifact missing / not a symlink ·
17 skill- or agent-name collision · 18 unresolvable `{{skill:}}`/`{{agent:}}`/`{{tool:}}` slot ·
19 a link another entry already records · 20 no harness recorded (or none known for a `{{tool:}}` slot) · 21 not a capability id,
or a symlinked render directory · 22 nothing staged · 23 the staged render bakes its own
staging path or drops a linked target · 24 a path the layout forbids there · 26 an
interrupted swap was put back · 27 `remove` while another entry still links into the render ·
28 `swap` of a staged file edited where nothing may be adapted · 29 `adapt` got no usable edits · 30 the skills CLI failed.

## The rendered tree — `swap`, `discard`

Every render lives at `<aos_home>/rendered/<id>/`: unversioned, machine-local build output,
and every harness link points into it. Inside the household, `render` writes only under
`rendered/.staging/<id>/`, `<id>` being the capability rendered (exit **24** otherwise,
checked on the resolved path; an `--out` outside the household stays allowed). `record` and
`rehash` refuse a staged path (**24**). `remove <id>` refuses (**27**, `STILL_LINKED` lines
on stderr) while another entry's `links` or `uses_links` point at `rendered/<id>` or inside
it, judged on the recorded path.

- `swap <id>` puts the staged render live. The live one is renamed to
  `rendered/.replaced/<id>`, the staged one renamed in, and the replaced one sent to the OS
  trash (`send2trash`), so a link into `rendered/<id>` never points at nothing for longer than
  one rename. It refuses, without moving anything:
  - an id outside the kit's name grammar, or a symlinked directory (**21**);
  - nothing staged (**22**);
  - a staged file that names its own `.staging/<id>` path, or a staged tree missing a
    recorded link target (**23**).

  A `.replaced/<id>` left by a crash is trashed when a live render exists, and put back live
  (**26**) when none does.
- `discard <id>` sends the staged render to the trash; the live one is untouched.

`link <id>` turns the placement table into symlinks at the cheat-sheet's `mapping.skill.where`,
and prints the matching `record` flags. Root skills go to `--agent`, else to the agents the
lockfile names, else to `main`. It checks everything first and writes nothing when a path holds
what this capability did not put there (**19**), an agent's folder is missing (**14**; `--adopted` names the existing agent it runs as) or a
provider is not live (**16**). A place the sheet does not give as one path is printed `by hand:`.

## The harness record

`harness set <runtime>` writes `<aos_home>/.aos/harness.yml` — `{harness, sheet, cli}` — once per
household (machine-local, written only through this tool); `harness show` exits **20** when nothing
is recorded. `render` ships every cheat-sheet: one household can serve several harnesses.
`aos-session` reads the record: `sheet` is where `mapping.session` lives, and `cli` is the absolute path
of the harness launcher, resolved here from the first word of the kit sheet's `mapping.session.open`,
so a caller with a reduced PATH still reaches the harness. Run `harness set` again if it moves.

## Skill names (§2.5)

`skills` prints each declared skill's **installed name** — the identity it ships under, and
the only name a harness ever sees. It is computed, never authored:

```
prefix           = skill_prefix if declared and non-empty, else "<capability-id>-"
installed name   = the id itself, if the id is the capability id (the entry skill)
                   the id itself, if it already starts with the prefix (never doubled)
                   prefix + id, otherwise
```

`--check` is the install gate. It fails with **17** if any installed name is already
claimed, looking in three places: every capability under `<aos_home>/upstream` and
`<aos_home>/personal`, the skill links the lockfile records for *other* capabilities, and each
`--harness-skills DIR` (a skills directory the harness itself reads — both `<name>/` dirs
and flat `<name>.md` files). Links this capability already owns are exempt, so re-installing
and upgrading are clean. A collision is resolved upstream by renaming the skill — never by
renaming at install time.

The first two sources need a household. It resolves from `--home`, `$AOS_HOME`, else `~/aos`
— but **read the `checked:` lines the clean report prints**: a source it could not reach is
named in capitals. "Clean" against two of three sources is not clean, so pass `--home` and
the harness's skills dirs explicitly.

## From other repos — `vendor`

For skills, `<aos_home>/vendor` is a [skills.sh](https://skills.sh) project: `.agents/skills/<name>/` plus
`skills-lock.json` (repo, commit, content hash). The CLI is pinned in the tool
(`npx -y skills@1.10.1`; `AOS_SKILLS_CLI` replaces it) and runs with telemetry off. The manifest
JSON's `vendored` rows come from `<owner>/<repo>/<skill>[@<tag>]` lines in an agent's `skills:` and in a
skill's `metadata.aos.requires`. `vendor stage <dir>` adds what is missing and `vendor stage
--update` updates everything, both in `vendor/.staging/`; `vendor swap` puts it live. A skill
holding a symlink out of its own folder is refused (**23**), a second repo for a name in use too
(**17**). `vendor remove` refuses a skill a recorded link targets (**27**).

Capabilities use the same `stage` → `swap`, fetched with `git` from GitHub (`AOS_GIT_BASE` replaces
`https://github.com/`): `capabilities/<id>/` of the repo becomes `vendor/capabilities/<id>/`, with
repo, ref and commit in `capabilities-lock.json`. `<ref>` is a branch, a tag or a full commit; none
means the default branch. `stage` also brings what the capability needs and the household lacks,
and prints everything in it that acts. An id the household already has is refused (**17**), and
`vendor remove` refuses an installed one (**27**).

## Agent names — the same identity, one directory over

Harnesses keep agents in a flat per-harness namespace too (`~/.hermes/profiles/<name>/`,
`~/.claude/agents/<name>.md`), so two capabilities shipping `archiver` silently override each
other. `agents <dir>` prints each `agents/<agent>/`'s **installed name**, computed by the
identical three lines above from the capability's `skill_prefix` — `archiver` in `kb` ships as
`kb-archiver`. There is no `agent_prefix` field: §2.2's rule of two, and no in-repo capability
wants divergent prefixes.

`--check` is the same single-owner gate under the same exit **17** — one code for one hazard,
whichever namespace it lands in — with the same never-rename-at-install-time rule. It reads
**two** of the three sources: the household's other capabilities and the lockfile's recorded
links. Enumerating the agents *already in the harness* is deferred, because it is a different
command per harness (`hermes profile list`, `ls ~/.claude/agents/`, `openclaw agents list`,
`ncl groups list`, `ls agents/`) for a source no shipped capability collides on today — and the
report says `NO --harness-agents SUPPORTED YET` in as many words rather than letting a skipped
source read as an empty one. A capability with no `agents/` directory prints nothing and exits
0; that is the common case, not an error.

`render` is the mechanical half of materialization: it copies `skills/<id>/` whole (with
`reference/`, `templates/`, `scripts/`) to `<out>/<installed-name>/`, rewrites the render's
frontmatter `name` to the installed name, and stamps `metadata.aos.origin: <cap>@<version>`. It
fills `{{mod: <key>}}` from the capability's MOD.md answers and `<aos_home>` with the household
path (never under a `templates/` folder), and prints `unfilled:` with the keys nothing answers.
It prints `adapt:` when the user's prose still has to be woven in — the skill declares
`metadata.aos.adapt: true`, or MOD.md lists it under `adapt:` — and `adapted: unchanged input`
when the live text was kept, because the lockfile's `adapted` digest (source + MOD prose)
still matches. `adapt <cap>` weaves it in: for each staged unit that is still the plain render,
one call of the cheat-sheet's `mapping.one_shot.run` gets the `*.md` bodies and the MOD.md
statements on stdin and answers with exact replacements, which the tool applies. A unit's edits
all apply or none does; an unusable answer is asked for once more, then exit **29** with the unit
unchanged. `swap` re-renders and refuses (**28**) any other difference. Re-running
with `--force` is byte-identical; without it, a non-empty destination is an error.

## Name slots — `{{skill:}}` and `{{agent:}}`

Installed names are computed, so shipped prose must never hardcode one: a `skill_prefix`
change would silently invalidate every reference. `render` substitutes, in every `*.md`
under the render:

| slot | becomes |
|---|---|
| `{{skill: <id>}}` | this capability's skill, at its installed name |
| `{{agent: <id>}}` | this capability's agent — same prefix; agents share one flat namespace with skills |
| `{{skill: <cap>/<id>}}` · `{{agent: <cap>/<id>}}` | another capability's, at *its* prefix |
| `{{tool: <server>/<tool>}}` | the harness's name for that MCP tool; `<server>` must be declared or referenced in `mcps:` (exit 18) |

`{{tool:}}` reads `mapping.mcp` (`tool_name`, optional `sanitize`) of the cheat-sheet for
`--harness <runtime>`, else the recorded harness (exit 20 if neither; exit 18 if the sheet has
no `tool_name`). Text with no `{{tool:}}` slot needs no harness.

A leading backslash makes the slot a literal example: `\{{skill: <id>}}` renders as
`{{skill: <id>}}`, neither substituted nor validated (the same escape works for
`{{mod:}}`) — needed because this capability documents the syntax it is itself rendered by.

A slot naming no declared skill/agent or an unresolvable capability is exit **18**: every error is printed and the render is removed,
so a half-substituted skill can never look complete to the next step. Cross-capability ids
resolve to the installed capability, then the referencing package's own root, then
`personal/`, then `upstream/`.

Lockfile entry fields (written only by `record`): `version`, `source_root` (which
household root shipped the capability), `artifacts` (path → sha256 — the render
files under `rendered/<id>/` and native artifacts), `links` (harness symlink path → `{target, agent}`: the target is read from the link
itself, the agent is `main` or an installed agent name; `verify` flags MISSING/RELINKED/DANGLING links), `uses_links` (the same shape, for
another capability's skill an agent's `skills:` line linked into one of its agents — kept
apart because `links` basenames are name claims and these are not), `cron_owned` (job ids),
`config_keys`, `env_lines` (variable *names*, never values), `scripts`. One owner per
link: `record` refuses (19) a path another entry already records, own or used. Tests:
`uv run tests/tool/test_cap.py` (black-box subprocess; stdout + exit codes are the
contract).
