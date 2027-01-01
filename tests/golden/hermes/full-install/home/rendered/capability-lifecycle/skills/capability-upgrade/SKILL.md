---
name: capability-upgrade
description: Upgrades installed aos capabilities by folding the user's uncaptured
  hand-edits into their MOD.md and re-applying it to fresh upstream, diff-gated before
  each render goes live. Use when the user says "update" or "upgrade" — the whole
  kit or one capability — or after a git pull of the aos upstream clone. Do NOT use
  for a capability that is not installed yet (that is capability-install) or to change
  what a capability does for this user (capability-evolve); this skill preserves existing
  personalization rather than adding any.
metadata:
  aos:
    origin: capability-lifecycle@0.16.0
---
# capability-upgrade

Not in context yet? Load the `capability-lifecycle` skill first — the map, the
contract, the overlay doctrine, and the Experience rules. The model: **MOD.md states
the user's deltas; upgrade = re-apply them to fresh upstream, into
`<KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/`.**
The current install is a drift source, never a merge input; the review gate is a diff of
the live render against the staged one, and only `aos-cap swap` puts a render live.

1. Scope: the named capability, else every entry in `aos-cap list`.
2. Kit-wide: pull `<KIT>/tests/.sandbox/aos-home/upstream` from the canonical remote (`git pull
   upstream main` when an `upstream` remote exists, else `git pull`) — it cannot touch
   `personal/`, a different repo. On a non-`main` branch (a contributor dogfooding a
   change, or a self-drafted cheat-sheet branch): skip the pull, say so, name the
   branch, and say how to resume upstream updates
   (`git -C <KIT>/tests/.sandbox/aos-home/upstream switch main`). A capability
   needs work when its manifest version (`aos-cap manifest`) ≠ its lockfile version.
   What comes from other repos comes along: `aos-cap vendor stage --update` prints each new
   version. Skills and capabilities go live in one swap, so show both in one gate:
   `diff -ruN` of `<KIT>/tests/.sandbox/aos-home/vendor/.agents/skills` and of `<KIT>/tests/.sandbox/aos-home/vendor/capabilities`,
   each against its twin under `<KIT>/tests/.sandbox/aos-home/vendor/.staging/`. Read it all per the `capability-lifecycle` skill's
   `reference/outside.md`, step 2, and ask even when the root MOD.md says auto-accept:
   it is a stranger's text your agents will follow, and any script in it will run. Yes →
   `aos-cap vendor swap`; no → `aos-cap vendor discard`. An updated capability is then one more
   entry of step 3; for skills, links and records do not change. Exit 30 → say what could not
   be reached (one dead repo stops every update) and continue; a stale reference is never a blocker.
3. Per capability needing work, `capability-lifecycle` first (step 3 in full, `swap` included:
   `aos-cap adapt` and `aos-cap link` read the live harness sheet):
   a. `aos-cap verify <id>` — two classes, two responses. *Artifact drift*
      (a render file's hash changed = the user's hand-edit) → fold each into
      MOD.md first per the `capability-lifecycle` skill's `reference/overlay.md` (edit the
      statement that covers it — never
      append a contradicting one) ("you changed X — keeping it").
      *Link damage* (`MISSING LINK`, `NOT A LINK (copies are banned)`, `RELINKED`,
      `DANGLING LINK`) is not a hand-edit and never folds: re-create the link from the
      lockfile's recorded target, say what you repaired, and stop if the target itself
      is gone (that is a broken install, not an upgrade). A
      fold that reaches beyond the `{{mod}}` slots is mechanism-shaped — note it for
      the promotion judgment (overlay.md, Promote and retire), end of conversation.
   b. Name gate: `aos-cap --home <KIT>/tests/.sandbox/aos-home skills <dir> --check --harness-skills <dir> …`
      (one `--harness-skills` per skills dir this harness reads). Upstream may have renamed or added a skill, so the installed
      names can differ from the recorded links — a rename means drop the old link in
      step d and link the new name in step f. Exit 17 → stop and report; never rename locally. This
      capability's own links are exempt, so a plain re-render is always clean. If it ships
      `agents/`, gate those too in the same breath: `aos-cap --home <KIT>/tests/.sandbox/aos-home agents <dir>
      --check` — same flat namespace, same exit 17, same never-rename-locally. It checks
      two of three sources and names the third (agents already in the harness — no
      enumeration yet) in capitals.
   c. **Re-render into staging.** A `.staging/<id>` left by an abandoned gate goes first:
      `aos-cap discard <id>`. Then `aos-cap render <dir> <skill-id> --out
      <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/skills` per skill, and per agent `--agent <agent>
      --out <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>/agents`, plus any other subtree the
      briefing pins (`adapters/`, say, leaving `__pycache__` and `*.pyc` behind). Where the
      render prints `adapt:`, run `aos-cap adapt <id>` and read what it wrote, as install does
      (the `capability-lifecycle` skill's `reference/overlay.md`, The transform);
      `adapted: unchanged input` needs nothing. Interview only new or `re_ask` questions, then
      re-render with `--force`. A skill whose installed name changed is simply absent from the staged
      tree, and the gate shows it as removed; so does a changed agent body, which is
      rewritten into the identity file for an agent this capability created, never for an
      adopted one. Then STAGE any native-plan changes per the
      cheat-sheet (load it now if not in context).
   d. GATE: `diff -ruN -x __pycache__ -x '*.pyc' <KIT>/tests/.sandbox/aos-home/rendered/<id>
      <KIT>/tests/.sandbox/aos-home/rendered/.staging/<id>` — the live render against the staged one, per
      file. It shows files the re-render added and files it dropped, including any file
      the user added by hand inside the live render. Bytecode is left out: a live render
      grows it as it runs. Show it with the native plan, and with every recorded link whose
      target the staged tree no longer holds (a dropped or renamed skill) — `aos-cap swap`
      refuses to leave one dangling (exit 23, naming the target). Exit 28 names an edit outside
      an adapted body: undo it, or list the skill under `adapt:` when it carries the user's words. One in another entry's
      `uses_links` is that capability's: `aos-cap discard <id>`, stop, and say which
      capability must stop using the skill first. Approve → delete each such link of this
      entry's own and re-`record` the entry without it (the full set from `aos-cap show`,
      minus those links), then `aos-cap swap <id>`: the staged render goes live and the
      old one goes to the OS trash. Decline → `aos-cap discard <id>`, and stop; the live
      render and its links are untouched.
   e. **Re-install the capability's own tool if it ships one**, before recording:
      `uv tool install --force --from <dir>/tool <package>`. Nothing else in this flow updates
      a binary, and `uv` will otherwise serve whatever it has cached — so an upgrade that
      re-renders every skill can leave the executable those skills call several versions
      behind, with the prose describing behaviour the binary does not have. `--force` is what
      makes it re-resolve; the version in the tool's `pyproject.toml` tracks the capability's,
      so a bumped capability is a bumped package.
   f. **Reconcile links, then EXECUTE.** Compare the entry's recorded `links` and
      `uses_links` with what the fresh package declares — `aos-cap link <id> --dry-run`, which
      keeps root skills with the agents the recorded `links` name — plus the cheat-sheet's
      standing links, and any link a MOD
      statement sanctions. Declared but missing → `aos-cap link <id>` creates it; the same for an
      `aos-cap mcps <dir>` row it lacks (a `preferred` capability installed since). Recorded but not
      declared → show it and ask; **never drop or move a link silently** — that is how a
      provider's upgrade once broke a consumer for weeks. Another entry's `uses_links` into
      this capability's render are that entry's: never touch them. A link this entry
      records that another capability's `skills:` lines now declare moves to that capability:
      re-record this entry without it first, then the other with `--uses-link` (exit 19
      enforces the order). Then EXECUTE the native plan (links survive a swap
      untouched, because the path is the same — verify, don't assume); a hook whose command or script changed must be
      re-approved and re-verified per the cheat-sheet — the consent was for the old one.
      `aos-cap record <id>` with the full updated set
      (start from `aos-cap show` — `record` replaces the entry wholesale, never call it
      with a partial list; keep `--source-root`, `--link` and `--uses-link` records, each as `<agent>=<path>`), then
      `aos-cap verify` with no argument, so a link another entry depends on is checked
      too.
   g. Retirement pass (overlay.md, Promote and retire): fresh upstream now
      covers a MOD statement — a new interview question over its subject, or the
      behavior baked in → offer to retire it (diff-shown; written only through
      capability-evolve).
4. Report per capability: upstream changes taken, MOD statements re-applied, statements
   retired, anything folded in step a, any skill renamed — and at
   most one promotion offer, if a fold qualified.
