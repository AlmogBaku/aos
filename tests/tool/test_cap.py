#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6.0", "typer>=0.15", "aos-cap"]
#
# [tool.uv.sources]
# aos-cap = { path = "../../capabilities/capability-lifecycle/tool", editable = true }
# ///
"""Tier-0 tests for the capability-lifecycle `aos-cap` tool.

In-process via typer's CliRunner, invoking the same `aos_cap.cli:app` that
`[project.scripts] aos-cap = "aos_cap.cli:main"` wires up — the exit code and the report
text (stdout/stderr) are the whole contract, and no import here reaches below `cli.py`'s
own `app` object. `InstalledScriptTest` at the bottom is the one subprocess class left:
proving that console script actually resolves and runs is the single thing an in-process
CliRunner call structurally cannot do, since it never leaves this process and so never
reads `[project.scripts]` or crosses a process boundary.

One class per module boundary in the tool, so a failure names the module that broke.
What each class must cover — every verb, every failure mode, and the bug behind each
regression pin — is mapped in `COVERAGE-cap.md`, which is diffable against this file:

  grep -o '^- \\[ \\] test_\\w*' tests/tool/COVERAGE-cap.md | sed 's/^- \\[ \\] //' | sort
  grep -o '  {four spaces}def test_\\w*' tests/tool/test_cap.py | sed 's/.*def //' | sort

(spelled with a placeholder above on purpose: the real pattern is four spaces, and
written literally this line would match itself and show up as a phantom test name.)

Run: uv run tests/tool/test_cap.py
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from typer.testing import CliRunner

from aos_cap.cli import app

# `send2trash` fixes its trash directory from $XDG_DATA_HOME the first time it is imported,
# and every test here runs in this one process — so a per-test XDG_DATA_HOME would be read
# once and ignored after. Pin one throwaway trash for the whole run, before anything can
# import it: no test ever reaches the developer's real trash, and each test empties it.
TRASH_HOME = Path(tempfile.mkdtemp(prefix="aos-cap-test-trash-"))
os.environ["XDG_DATA_HOME"] = str(TRASH_HOME)
import send2trash  # noqa: E402,F401 — imported after the pin, on purpose

REPO = Path(__file__).resolve().parents[2]
TOOL_DIR = REPO / "capabilities/capability-lifecycle/tool"

_runner = CliRunner()

VALID_MANIFEST = """---
id: democap
version: 1.2.3
tags: [usecase]
summary: A demo capability for lock tests.
---
# democap briefing
"""

SKILL_MD = "---\nname: {name}\ndescription: {name}. Use when testing {name}.\n---\nbody\n"


def write_cap(home, cap_id, skills, prefix=None, root="upstream", version="1.0.0",
              agents=(), depends=()):
    """Write a fixture capability under <aos_home>/<root>/capabilities/ and return its dir.

    Module-level, taking `home` as a parameter, rather than a method on a shared base
    class: the test classes here are deliberately concrete leaves (CLAUDE.md's note that
    `BaseToolTest` is a leaf, not a base), and three byte-identical copies of this is a
    worse answer than one function they each call.

    `skills` become root skills, found by presence. `agents` writes an
    `agents/<name>/AGENTS.md` per id — extended here rather than in a second builder,
    since an agent is one more thing the same package ships and a parallel
    `write_cap_with_agents` would drift from this one on the next field.
    """
    cap = home / root / "capabilities" / cap_id
    (cap / "skills").mkdir(parents=True)
    dep = (f"depends:\n  capabilities: [{', '.join(depends)}]\n" if depends else "")
    cap.joinpath("CAPABILITY.md").write_text(
        f"---\nid: {cap_id}\nversion: {version}\ntags: [usecase]\n"
        f"summary: Fixture capability {cap_id}.\n"
        + dep
        + (f"skill_prefix: {prefix}\n" if prefix is not None else "")
        + f"---\n# {cap_id}\n")
    cap.joinpath("README.md").write_text(f"# {cap_id}\n")
    for s in skills:
        (cap / "skills" / s).mkdir()
        (cap / "skills" / s / "SKILL.md").write_text(SKILL_MD.format(name=s))
    for a in agents:
        write_agent(cap, a)
    return cap


def write_agent(cap, agent, front="model_class: balanced\n", body="You are {a}.\n"):
    """`agents/<agent>/AGENTS.md`: frontmatter is the wiring, the body the system prompt."""
    (cap / "agents" / agent).mkdir(parents=True, exist_ok=True)
    (cap / "agents" / agent / "AGENTS.md").write_text(
        f"---\n{front}---\n{body.format(a=agent)}")
    return cap / "agents" / agent


def write_private_skill(cap, agent, skill):
    """An agent-private skill: `agents/<agent>/skills/<skill>/SKILL.md`."""
    d = cap / "agents" / agent / "skills" / skill
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(SKILL_MD.format(name=skill))
    return d


class Result:
    """Adapts typer's CliRunner Result to the subprocess.CompletedProcess-shaped surface
    (.returncode/.stdout/.stderr) the assertions in this file are written against — the
    invocation layer is what changed, not the contract being asserted."""

    def __init__(self, cli_result):
        self._r = cli_result

    @property
    def returncode(self):
        return self._r.exit_code

    @property
    def stdout(self):
        return self._r.stdout

    @property
    def stderr(self):
        return self._r.stderr


@contextlib.contextmanager
def chdir(path):
    """`contextlib.chdir` is 3.11+ and this file's floor is 3.10, so: the same thing.

    Needed because CliRunner runs in *this* process and therefore inherits its cwd —
    unlike the subprocess era, where `cwd=` was free. Some behaviours here are genuine
    functions of the process cwd (a relative `--artifact`, a relative capability dir),
    and one is pinned as NOT being one: the household never comes from the cwd.

    Deliberately not `CliRunner.isolated_filesystem()`: that makes its own temp dir, and
    every test below needs the household it built, not a fresh empty one."""
    before = os.getcwd()
    os.chdir(str(path))
    try:
        yield
    finally:
        os.chdir(before)


def run(args, env_extra=None, cwd=None):
    """In-process invocation of the same `app` the installed `aos-cap` script wires to.

    `AOS_HOME` is popped and HOME is a fresh empty directory for every call, unless the
    test sets either on purpose: the household is `--home`, else `$AOS_HOME`, else
    `~/aos`, so an inherited AOS_HOME would redirect the tests that assert resolution, and
    an inherited HOME would point the rest at the developer's real `~/aos`. `cwd`, when
    given, is applied for the duration of the call."""
    with tempfile.TemporaryDirectory() as home, \
            (chdir(cwd) if cwd else contextlib.nullcontext()):
        env = {"AOS_HOME": None, "HOME": home, **(env_extra or {})}
        return Result(_runner.invoke(app, list(args), env=env, catch_exceptions=False))


class ManifestTest(unittest.TestCase):
    """`manifest` — §2.2 validation, and the exit-12 family. Mirrors
    `aos_cap.manifest` + `aos_cap.frontmatter`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.cap_dir = self.home / "capabilities" / "democap"
        (self.cap_dir / "skills" / "democap").mkdir(parents=True)
        (self.cap_dir / "CAPABILITY.md").write_text(VALID_MANIFEST)
        (self.cap_dir / "README.md").write_text("# democap\n\n| a | b |\n|---|---|\n")
        (self.cap_dir / "skills" / "democap" / "SKILL.md").write_text(
            "---\nname: democap\ndescription: demo. Use when testing.\n---\nbody\n")

    def tearDown(self):
        self.tmp.cleanup()

    def manifest(self, *args):
        return run(["--home", str(self.home), "manifest", *args])

    def rewrite(self, old, new):
        mf = self.cap_dir / "CAPABILITY.md"
        mf.write_text(VALID_MANIFEST.replace(old, new))
        return mf.parent

    # -- valid packages ----------------------------------------------------
    def test_manifest_valid_prints_json(self):
        r = self.manifest(str(self.cap_dir))
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["id"], "democap")
        self.assertEqual(data["version"], "1.2.3")

    def test_manifest_x_fields_allowed(self):
        # `x-*` is reserved in CAPABILITY.md — our schema — for THIRD parties.
        r = self.manifest(str(self.rewrite("summary:", "x-vendor: hi\nsummary:")))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_manifest_accepts_all_shipped_capabilities(self):
        # drift guard: the tool must accept every in-repo manifest the lint accepts
        for cap in sorted((REPO / "capabilities").iterdir()):
            if (cap / "CAPABILITY.md").is_file():
                r = self.manifest(str(cap))
                self.assertEqual(r.returncode, 0, f"{cap.name}: {r.stderr}")

    def test_depends_resolves_across_the_two_household_roots(self):
        """PIN: the check was `cap_dir.parent / dep` — the SIBLING directory only — so a
        capability in `personal/` declaring a dependency on one in `upstream/` failed
        validation on a CORRECT declaration. That is every capability `capability-build`
        writes. Resolution is personal/ first, then upstream/, per the install contract."""
        write_cap(self.home, "kbc", ["kbc"], root="upstream")
        mine = write_cap(self.home, "mine", ["mine"], root="personal", depends=["kbc"])
        r = self.manifest(str(mine))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # -- exit 12 -----------------------------------------------------------
    def test_manifest_unknown_key_rejected(self):
        r = self.manifest(str(self.rewrite("summary:", "sneaky: yes\nsummary:")))
        self.assertEqual(r.returncode, 12)
        self.assertIn("sneaky", r.stderr)

    def test_manifest_bad_version_rejected(self):
        r = self.manifest(str(self.rewrite("1.2.3", "v1.2")))
        self.assertEqual(r.returncode, 12)
        self.assertIn("version", r.stderr)

    def test_manifest_cron_and_depends_rules(self):
        # One invocation reports EVERY problem: an installer fixing a manifest wants the
        # whole list, not the first line of it.
        cap = self.rewrite("---\n# democap",
                           "depends:\n  capabilities: [ghostcap]\n"
                           "cron:\n  - expr: \"0 4 * * *\"\n    agent: main\n---\n# democap")
        r = self.manifest(str(cap))
        self.assertEqual(r.returncode, 12)
        self.assertIn("ghostcap", r.stderr)      # missing dependency
        self.assertIn("id", r.stderr)            # cron job id required
        self.assertIn("prompt_ref", r.stderr)    # agent form needs prompt_ref
        self.assertIn("degraded", r.stderr)      # degraded required

    def test_manifest_cron_entry_needs_expr(self):
        # `cron` is the aos term (ALM-51): the entry's expression field is `expr`.
        cap = self.rewrite("---\n# democap", "cron:\n  - id: nightly\n    exec: true\n"
                                             "    degraded: manual\n---\n# democap")
        r = self.manifest(str(cap))
        self.assertEqual(r.returncode, 12)
        self.assertIn("expr", r.stderr)

    def test_manifest_malformed_shapes_exit_12(self):
        cap = self.rewrite("---\n# democap",
                           "depends: [not, a, mapping]\ncron: [oops]\n---\n# democap")
        r = self.manifest(str(cap))
        self.assertEqual(r.returncode, 12)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("mapping", r.stderr)

    def test_manifest_scalar_frontmatter_exit_12(self):
        (self.cap_dir / "CAPABILITY.md").write_text("---\njust a string\n---\nbody\n")
        r = self.manifest(str(self.cap_dir))
        self.assertEqual(r.returncode, 12)
        self.assertIn("mapping", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


class PackageFormatTest(unittest.TestCase):
    """The 0.5 package format: skills and agents are found by presence, an agent is
    `agents/<agent>/AGENTS.md`, its `skills:` list holds string references, and placement
    is derived. Mirrors `aos_cap.manifest` + `aos_cap.names.resolve_capability`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.cap = write_cap(self.home, "democap", ["democap", "recall"], prefix="demo-",
                             agents=["archiver"])

    def tearDown(self):
        self.tmp.cleanup()

    def manifest(self, cap=None):
        return run(["--home", str(self.home), "manifest", str(cap or self.cap)])

    def data(self, cap=None):
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def agent(self, front, name="archiver", body="You are {a}.\n"):
        write_agent(self.cap, name, front=front, body=body)

    def refs(self, *refs, name="archiver"):
        self.agent("skills: [" + ", ".join(refs) + "]\n", name)

    def rejected(self, *needles, cap=None):
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 12, r.stdout + r.stderr)
        for n in needles:
            self.assertIn(n, r.stderr)
        return r

    # -- manifest keys -----------------------------------------------------
    def test_skills_and_uses_keys_are_unknown(self):
        mf = self.cap / "CAPABILITY.md"
        for key in ("skills", "uses"):
            mf.write_text(mf.read_text().replace("---\n# democap", f"{key}: []\n---\n# democap"))
            self.rejected(f"unknown key '{key}'")
            mf.write_text(mf.read_text().replace(f"{key}: []\n", ""))

    def test_mcps_must_be_a_mapping(self):
        mf = self.cap / "CAPABILITY.md"
        mf.write_text(mf.read_text().replace("---\n# democap", "mcps: [a]\n---\n# democap"))
        self.rejected("mcps must be a mapping")
        mf.write_text(mf.read_text().replace("mcps: [a]", "mcps: {search: {url: x}}"))
        self.assertEqual(self.data()["mcps"], [
            {"name": "search", "agents": ["main"], "definition": {"url": "x"},
             "source": "democap"}])

    # -- skills found by presence ------------------------------------------
    def test_root_and_agent_private_skills_are_discovered(self):
        write_private_skill(self.cap, "archiver", "tidy")
        rows = {r["id"]: r for r in self.data()["skills"]}
        self.assertEqual(sorted(rows), ["democap", "recall", "tidy"])
        self.assertEqual(rows["recall"]["path"], "skills/recall")
        self.assertEqual(rows["tidy"]["path"], "agents/archiver/skills/tidy")
        self.assertEqual(rows["tidy"]["installed_name"], "demo-tidy")

    def test_a_skill_id_shipped_twice_names_both_paths(self):
        write_private_skill(self.cap, "archiver", "recall")
        self.rejected("'recall'", "skills/recall", "agents/archiver/skills/recall")

    def test_a_skill_id_in_two_agent_folders_is_rejected(self):
        write_agent(self.cap, "router")
        write_private_skill(self.cap, "archiver", "tidy")
        write_private_skill(self.cap, "router", "tidy")
        self.rejected("agents/archiver/skills/tidy", "agents/router/skills/tidy")

    def test_a_private_skill_id_must_be_a_valid_name(self):
        write_private_skill(self.cap, "archiver", "Bad_Id")
        self.rejected("Bad_Id")

    def test_a_private_skills_installed_name_is_gated(self):
        write_private_skill(self.cap, "archiver", "claude-sync")
        self.rejected("reserved")

    # -- agents found by presence ------------------------------------------
    def test_agent_folder_is_discovered_with_its_wiring(self):
        self.agent("model_class: strong\ntools: [web]\nworkspace: shared\n"
                   "mcps: {search: {url: 'https://x'}}\nx-vendor: 1\n")
        row = self.data()["agents"][0]
        self.assertEqual(row, {"id": "archiver", "installed_name": "demo-archiver",
                               "model_class": "strong", "tools": ["web"],
                               "workspace": "shared",
                               "mcps": {"search": {"url": "https://x"}}})

    def test_an_agent_folder_without_agents_md_is_rejected(self):
        (self.cap / "agents" / "ghost").mkdir()
        self.rejected("agents/ghost", "AGENTS.md")

    def test_a_stray_agent_yaml_is_rejected(self):
        (self.cap / "agents" / "old.agent.yaml").write_text("name: old\n")
        self.rejected("agents/old.agent.yaml", "agents/<name>/AGENTS.md")

    def test_a_name_key_in_agents_md_is_rejected(self):
        self.agent("name: archiver\n")
        self.rejected("agents/archiver/AGENTS.md", "unknown key 'name'")

    def test_an_empty_agent_body_is_rejected(self):
        self.agent("model_class: balanced\n", body="\n  \n")
        self.rejected("system prompt", "must not be empty")

    def test_agent_mcps_must_be_a_mapping(self):
        self.agent("mcps: [a]\n")
        self.rejected("mcps must be a mapping")

    def test_agent_installed_name_is_computed_from_the_folder(self):
        write_agent(self.cap, "kb-router")
        names = {a["id"]: a["installed_name"] for a in self.data()["agents"]}
        self.assertEqual(names, {"archiver": "demo-archiver", "kb-router": "demo-kb-router"})

    def test_cron_and_zone_owner_agents_are_agent_folders(self):
        mf = self.cap / "CAPABILITY.md"
        cron = ("cron:\n  - id: nightly\n    expr: \"0 4 * * *\"\n    agent: {a}\n"
                "    prompt_ref: agents/archiver/job.md\n    degraded: skip\n")
        (self.cap / "agents" / "archiver" / "job.md").write_text("do the job\n")
        mf.write_text(mf.read_text().replace("---\n# democap",
                                             cron.format(a="archiver") + "---\n# democap"))
        self.assertEqual(self.manifest().returncode, 0)
        mf.write_text(mf.read_text().replace("agent: archiver", "agent: ghost"))
        self.rejected("agent 'ghost' is not main or a declared agent")
        mf.write_text(mf.read_text().replace("agent: ghost", "agent: archiver").replace(
            "---\n# democap", "kb:\n  zones:\n    - {path: a, owner_agent: ghost}\n---\n# democap"))
        self.rejected("owner_agent 'ghost'")

    # -- an agent's skills: references -------------------------------------
    def test_a_one_segment_reference_grants_a_root_skill(self):
        self.refs("recall")
        rows = {r["id"]: r for r in self.data()["skills"]}
        self.assertEqual(rows["recall"]["agents"], ["main", "archiver"])
        self.assertEqual(rows["democap"]["agents"], ["main"])

    def test_one_segment_naming_an_own_private_skill_is_rejected(self):
        write_private_skill(self.cap, "archiver", "tidy")
        self.refs("tidy")
        self.rejected("private to agent 'archiver'", "need no line")

    def test_one_segment_naming_another_agents_private_skill_is_rejected(self):
        write_agent(self.cap, "router")
        write_private_skill(self.cap, "router", "tidy")
        self.refs("tidy")
        self.rejected("private to agent 'router'")

    def test_one_segment_naming_nothing_is_rejected(self):
        self.refs("ghost")
        self.rejected("no root skill 'ghost'")

    def test_two_segments_name_another_capabilitys_root_skill(self):
        write_cap(self.home, "kb", ["kb", "capture"], prefix="kb-")
        self.refs("kb/capture")
        data = self.data()
        self.assertEqual(data["uses"], [{"capability": "kb", "skill": "capture",
                                         "agents": ["archiver"],
                                         "installed_name": "kb-capture"}])
        self.assertEqual(data["requires"], ["kb"])

    def test_two_segments_need_a_resolvable_capability_and_an_on_disk_root_skill(self):
        kb = write_cap(self.home, "kb", ["kb"], prefix="kb-")
        write_agent(kb, "keeper")
        write_private_skill(kb, "keeper", "hidden")
        for ref, needle in (("ghostcap/x", "capability 'ghostcap'"),
                            ("kb/nosuch", "ships no root skill 'nosuch'"),
                            ("kb/hidden", "ships no root skill 'hidden'"),
                            ("democap/recall", "use 'recall'")):
            self.refs(ref)
            self.rejected(needle)

    def test_unsupported_reference_forms_are_rejected(self):
        self.agent("skills:\n  - a/b/c/d\n")
        self.rejected("'a/b/c/d'", "reference form is not supported")
        self.agent("skills:\n  - ./skills/recall\n")
        self.rejected("reference form is not supported")
        self.agent("skills:\n  - {adapt: recall}\n")
        self.rejected("reference form is not supported")
        self.agent("skills: [recall, recall]\n")
        self.rejected("'recall'", "reference form is not supported")

    def test_uses_rows_group_agents_per_provider_skill(self):
        write_cap(self.home, "kb", ["kb", "capture", "recall2"], prefix="kb-")
        write_agent(self.cap, "router", front="skills: [kb/capture]\n")
        self.refs("kb/capture", "kb/recall2")
        uses = self.data()["uses"]
        self.assertEqual([(u["skill"], u["agents"]) for u in uses],
                         [("capture", ["archiver", "router"]), ("recall2", ["archiver"])])

    # -- placement ---------------------------------------------------------
    def test_placement_has_no_used_by(self):
        write_private_skill(self.cap, "archiver", "tidy")
        self.refs("recall")
        data = self.data()
        rows = {r["id"]: r["agents"] for r in data["skills"]}
        self.assertEqual(rows, {"democap": ["main"], "recall": ["main", "archiver"],
                                "tidy": ["archiver"]})
        self.assertNotIn("used_by", self.manifest().stdout)

    def test_skills_verb_prints_placement_then_uses(self):
        write_cap(self.home, "kb", ["kb", "capture"], prefix="kb-")
        self.refs("recall", "kb/capture")
        r = run(["--home", str(self.home), "skills", str(self.cap)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "democap\tdemocap\tmain", "recall\tdemo-recall\tmain,archiver",
            "kb/capture\tkb-capture\tarchiver"])
        j = json.loads(run(["--home", str(self.home), "skills", str(self.cap),
                            "--json"]).stdout)
        self.assertEqual(j["uses"][0]["skill"], "capture")

    def test_skills_check_gates_private_skills_too(self):
        write_private_skill(self.cap, "archiver", "tidy")
        write_cap(self.home, "othercap", ["othercap", "tidy"], prefix="demo-",
                  root="personal")
        r = run(["--home", str(self.home), "skills", str(self.cap), "--check"])
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("demo-tidy", r.stderr)

    # -- capability lookup -------------------------------------------------
    def provider_prefix(self, cap):
        return self.data(cap)["uses"][0]["installed_name"]

    def consumer(self, root):
        cap = write_cap(self.home, "conscap", ["conscap"], root=root)
        write_agent(cap, "scribe", front="skills: [kbc/capture]\n")
        return cap

    def test_a_lockfile_entry_decides_the_root(self):
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="up-", root="upstream")
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="mine-", root="personal")
        cap = self.consumer("personal")
        self.assertEqual(self.provider_prefix(cap), "mine-capture")
        (self.home / ".aos" / "installs.lock.yaml").write_text(
            "version: 1\ninstalls:\n  kbc:\n    version: 1.0.0\n    source_root: upstream\n")
        self.assertEqual(self.provider_prefix(cap), "up-capture")

    def test_the_referencing_capabilitys_own_root_comes_first(self):
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="up-", root="upstream")
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="mine-", root="personal")
        self.assertEqual(self.provider_prefix(self.consumer("upstream")), "up-capture")

    def test_personal_then_upstream_when_the_own_root_lacks_it(self):
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="mine-", root="personal")
        self.assertEqual(self.provider_prefix(self.consumer("upstream")), "mine-capture")
        shutil.rmtree(self.home / "personal")
        (self.home / "personal").mkdir()
        write_cap(self.home, "kbc", ["kbc", "capture"], prefix="up-", root="upstream")
        self.assertEqual(self.provider_prefix(self.consumer("personal")), "up-capture")

    def test_an_id_in_both_roots_is_not_a_manifest_error(self):
        write_cap(self.home, "kbc", ["kbc"], root="upstream")
        write_cap(self.home, "kbc", ["kbc"], root="personal")
        mine = write_cap(self.home, "mine", ["mine"], root="personal", depends=["kbc"])
        self.assertEqual(self.manifest(mine).returncode, 0)


class LockfileTest(unittest.TestCase):
    """The seven verbs that own `<aos_home>/.aos/installs.lock.yaml` — `init record rehash
    verify show list remove`. Mirrors `aos_cap.lockfile` + `commands/lockfile.py`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        cap = self.home / "capabilities" / "democap"
        (cap / "skills" / "democap").mkdir(parents=True)
        (cap / "CAPABILITY.md").write_text(VALID_MANIFEST)
        (cap / "README.md").write_text("# democap\n")
        (cap / "skills" / "democap" / "SKILL.md").write_text(
            "---\nname: democap\ndescription: demo. Use when testing.\n---\nbody\n")
        self.a1 = self.home / "artifact-one.md"
        self.a2 = self.home / "artifact-two.md"
        self.a1.write_text("alpha\n")
        self.a2.write_text("beta\n")

    def tearDown(self):
        self.tmp.cleanup()

    def lock(self, *args, cwd=None, env=None):
        return run(["--home", str(self.home), *args] if cwd is None else list(args),
                   env_extra=env, cwd=cwd)

    def init(self):
        r = self.lock("init")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def record(self):
        return self.lock("record", "democap", "--version", "1.2.3",
                         "--artifact", str(self.a1), "--artifact", str(self.a2),
                         "--job", "job-abc123", "--config-key", "democap.run_hour")

    def make_link(self, name="skill-link"):
        target = self.home / "personal" / "capabilities" / "democap" / "skills" / "democap"
        target.mkdir(parents=True, exist_ok=True)
        (target / "SKILL.md").write_text("---\nname: democap\n---\nrendered\n")
        link = self.home / name
        link.symlink_to(target)
        return link, target

    # -- init --------------------------------------------------------------
    def test_init_creates_empty_lockfile(self):
        self.init()
        text = (self.home / ".aos" / "installs.lock.yaml").read_text()
        self.assertIn("version: 1", text)
        self.assertIn("installs:", text)

    def test_init_creates_aos_dir_on_fresh_clone(self):
        # `init` is the one verb allowed to find no .aos/ — it is what creates it.
        fresh = Path(self.tmp.name) / "fresh"
        fresh.mkdir()
        r = run(["--home", str(fresh), "init"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((fresh / ".aos" / "installs.lock.yaml").is_file())

    def test_init_over_existing_lockfile_errors(self):
        self.init()
        r = self.lock("init")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already exists", r.stderr)

    # -- record ------------------------------------------------------------
    def test_record_then_show(self):
        self.init()
        r = self.record()
        self.assertEqual(r.returncode, 0, r.stderr)
        s = self.lock("show", "democap")
        self.assertEqual(s.returncode, 0, s.stderr)
        entry = json.loads(s.stdout)
        self.assertEqual(entry["version"], "1.2.3")
        self.assertEqual(len(entry["artifacts"]), 2)
        self.assertIn("job-abc123", entry["cron_owned"])
        self.assertIn("democap.run_hour", entry["config_keys"])
        for sha in entry["artifacts"].values():
            self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_record_resolves_relative_paths(self):
        self.init()
        # cwd-dependent by design: a relative --artifact resolves against the process cwd,
        # and what is recorded must be absolute so a later verify from anywhere still passes.
        r = run(["record", "democap", "--version", "1.2.3",
                 "--artifact", "artifact-one.md"], cwd=str(self.home),
                env_extra={"AOS_HOME": str(self.home)})
        self.assertEqual(r.returncode, 0, r.stderr)
        s = run(["show", "democap"], cwd=str(Path(self.tmp.name)),
                env_extra={"AOS_HOME": str(self.home)})
        entry = json.loads(s.stdout)
        (path,) = entry["artifacts"].keys()
        self.assertTrue(Path(path).is_absolute())
        v = run(["verify", "democap"], cwd=str(Path(self.tmp.name)),
                env_extra={"AOS_HOME": str(self.home)})
        self.assertEqual(v.returncode, 0, v.stderr)

    def test_record_env_lines_and_scripts_roundtrip(self):
        self.init()
        r = self.lock("record", "democap", "--version", "1.2.3",
                      "--artifact", str(self.a1),
                      "--env-line", "MY_TOKEN_NAME", "--script", str(self.a2))
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertIn("MY_TOKEN_NAME", entry["env_lines"])   # the NAME, never the value
        self.assertEqual(len(entry["scripts"]), 1)

    def test_record_link_and_verify_clean(self):
        self.init()
        link, target = self.make_link()
        r = self.lock("record", "democap", "--version", "1.2.3",
                      "--artifact", str(target / "SKILL.md"), "--link", f"main={link}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 links", r.stdout)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(entry["links"], {str(link): {"target": str(target), "agent": "main"}})
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 0, v.stderr)

    def test_link_value_without_agent_is_a_usage_error(self):
        self.init()
        link, _ = self.make_link()
        for flag in ("--link", "--uses-link"):
            for value in (str(link), f"={link}", f"a/b={link}"):
                r = self.lock("record", "democap", "--version", "1.2.3", flag, value)
                self.assertEqual(r.returncode, 1, (flag, value, r.stderr))
                self.assertIn("<agent>=<path>", r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_link_path_is_everything_after_the_first_equals(self):
        self.init()
        link, target = self.make_link("odd=name")
        r = self.lock("record", "democap", "--version", "1.2.3", "--link", f"scribe={link}")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(entry["links"], {str(link): {"target": str(target), "agent": "scribe"}})

    def test_show_agent_filters_links_and_uses_links(self):
        self.init()
        a, _ = self.make_link("own-main")
        b, _ = self.make_link("own-scribe")
        c, _ = self.make_link("used-main")
        d, _ = self.make_link("used-scribe")
        r = self.lock("record", "democap", "--version", "1.2.3",
                      "--link", f"main={a}", "--link", f"scribe={b}",
                      "--uses-link", f"main={c}", "--uses-link", f"scribe={d}")
        self.assertEqual(r.returncode, 0, r.stderr)
        both = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual((len(both["links"]), len(both["uses_links"])), (2, 2))
        one = json.loads(self.lock("show", "democap", "--agent", "scribe").stdout)
        self.assertEqual(list(one["links"]), [str(b)])
        self.assertEqual(list(one["uses_links"]), [str(d)])
        self.assertEqual(one["version"], "1.2.3")
        r = self.lock("show", "democap", "--agent", "nobody")
        self.assertEqual(r.returncode, 0, r.stderr)
        none = json.loads(r.stdout)
        self.assertEqual((none["links"], none["uses_links"]), ({}, {}))

    def test_source_root_defaults_and_records(self):
        self.init()
        self.record()
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(entry["source_root"], "upstream")
        r = self.lock("record", "democap", "--version", "1.2.3",
                      "--artifact", str(self.a1), "--source-root", "personal")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(entry["source_root"], "personal")

    def test_relative_and_absolute_links_compare_equal(self):
        """PIN: link targets are stored absolute + lexically normalized and deliberately
        NOT resolve()d, so the two spellings of one destination compare equal — otherwise
        a relatively-spelled link (or a household under a symlinked path) reads as drift
        and every verify reports a break that is not there."""
        self.init()
        link, target = self.make_link()
        self.lock("record", "democap", "--version", "1.2.3", "--link", f"main={link}")
        link.unlink()
        link.symlink_to(os.path.relpath(target, link.parent))
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 0, v.stdout + v.stderr)

    def test_record_missing_artifact_clean_error(self):
        self.init()
        r = self.lock("record", "democap", "--version", "1.2.3",
                      "--artifact", str(self.home / "no-such.md"))
        self.assertEqual(r.returncode, 16)
        self.assertIn("no-such.md", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_record_link_on_regular_file_errors(self):
        self.init()
        r = self.lock("record", "democap", "--version", "1.2.3", "--link", f"main={self.a1}")
        self.assertEqual(r.returncode, 16)
        self.assertIn("not a symlink", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_symlink_as_artifact_rejected(self):
        # Hashing through a link would silently record the target's identity instead.
        self.init()
        f = self.home / "real.md"
        f.write_text("x\n")
        ln = self.home / "link-to-file.md"
        ln.symlink_to(f)
        r = self.lock("record", "democap", "--version", "1.2.3", "--artifact", str(ln))
        self.assertEqual(r.returncode, 16)
        self.assertIn("--link", r.stderr)

    # -- rehash ------------------------------------------------------------
    def test_rehash_refreshes_only_hashes(self):
        self.init()
        self.record()
        self.a1.write_text("alpha v2\n")
        r = self.lock("rehash", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 0, v.stderr)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(len(entry["artifacts"]), 2)
        self.assertIn("job-abc123", entry["cron_owned"])

    def test_rehash_refuses_to_empty_an_entry(self):
        """PIN: when every recorded artifact is gone, that is a broken install and not a
        rehash. Emptying the entry would make the very next `verify` report clean — the
        drift check would be silently answering about nothing."""
        self.init()
        self.record()
        self.a1.unlink()
        self.a2.unlink()
        r = self.lock("rehash", "democap")
        self.assertEqual(r.returncode, 16)
        entry = json.loads(self.lock("show", "democap").stdout)
        self.assertEqual(len(entry["artifacts"]), 2)   # entry left intact

    # -- verify ------------------------------------------------------------
    def test_verify_clean_and_drift(self):
        self.init()
        self.record()
        r = self.lock("verify", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("clean", r.stdout)
        self.a2.write_text("mutated\n")
        r = self.lock("verify", "democap")
        self.assertEqual(r.returncode, 13)
        self.assertIn("artifact-two.md", r.stdout)

    def test_verify_flags_missing_and_retargeted_link(self):
        self.init()
        link, _ = self.make_link()
        self.lock("record", "democap", "--version", "1.2.3", "--link", f"main={link}")
        link.unlink()
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 13)
        self.assertIn("MISSING LINK", v.stdout)
        link.symlink_to(self.home / "elsewhere")
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 13)
        self.assertIn("RELINKED", v.stdout)

    def test_verify_flags_dangling_link(self):
        self.init()
        link, target = self.make_link()
        self.lock("record", "democap", "--version", "1.2.3", "--link", f"main={link}")
        (target / "SKILL.md").unlink()
        target.rmdir()
        v = self.lock("verify", "democap")
        self.assertEqual(v.returncode, 13)
        self.assertIn("DANGLING LINK", v.stdout)

    def test_verify_unknown_capability(self):
        self.init()
        r = self.lock("verify", "nope")
        self.assertEqual(r.returncode, 14)

    # -- show / list / remove ---------------------------------------------
    def test_show_unknown_capability(self):
        self.init()
        r = self.lock("show", "nope")
        self.assertEqual(r.returncode, 14)

    def test_list_and_remove(self):
        self.init()
        self.record()
        r = self.lock("list")
        self.assertIn("democap", r.stdout)
        self.assertIn("1.2.3", r.stdout)
        r = self.lock("remove", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.lock("list")
        self.assertNotIn("democap", r.stdout)


class HouseholdTest(unittest.TestCase):
    """Resolving the household root: `home`, `--home`, `$AOS_HOME`, the `~/aos` default —
    the exit-15 family. Mirrors `aos_cap.household`. Nothing is discovered from the cwd,
    and the cwd-sensitive tests here run from cwds chosen to prove it (see `chdir`)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.home = self.dir / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.artifact = self.home / "artifact-one.md"
        self.artifact.write_text("alpha\n")
        # A HOME of the test's own, for the `~/aos` default: `run()` otherwise hands every
        # call a fresh empty one.
        self.user = self.dir / "user"
        self.user.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def cap(self, cap_id, skills, **kw):
        return write_cap(self.home, cap_id, skills, **kw)

    def seed_lockfile(self):
        r = run(["--home", str(self.home), "init"])
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run(["--home", str(self.home), "record", "democap", "--version", "1.2.3",
                 "--artifact", str(self.artifact)])
        self.assertEqual(r.returncode, 0, r.stderr)

    def bare(self, name):
        d = self.dir / name
        d.mkdir()
        return d

    def as_user(self, **extra):
        return {"HOME": str(self.user), **extra}

    # -- home --------------------------------------------------------------
    def test_home_verb_prints_resolved_root(self):
        self.seed_lockfile()
        r = run(["--home", str(self.home), "home"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), str(self.home))
        r = run(["home"], env_extra=self.as_user())      # no ~/aos at all
        self.assertEqual(r.returncode, 15)

    def test_explicit_home_without_state_dir_errors(self):
        # An explicit --home with no .aos/ is an error, not a fresh start: only `init`
        # may create one.
        cap = self.cap("democap", ["democap"])
        r = run(["--home", str(self.bare("bare")), "skills", str(cap), "--check"])
        self.assertEqual(r.returncode, 15)

    def test_init_requires_explicit_clone(self):
        # `init` creates state, so the household is named rather than defaulted — even
        # with a `~/aos` right there to default to.
        (self.user / "aos").mkdir()
        r = run(["init"], env_extra=self.as_user())
        self.assertEqual(r.returncode, 15)
        self.assertIn("--home", r.stderr)
        self.assertFalse((self.user / "aos" / ".aos").exists())

    # -- the default -------------------------------------------------------
    def test_the_default_is_tilde_aos_never_a_dot_aos_above_cwd(self):
        """PIN: the household was the first `.aos/` found walking up from the cwd, so any
        project folder carrying one became the household for every verb run beneath it."""
        (self.user / "aos" / ".aos").mkdir(parents=True)
        stray = self.dir / "project"
        (stray / ".aos").mkdir(parents=True)
        deep = stray / "src" / "deep"
        deep.mkdir(parents=True)
        r = run(["home"], env_extra=self.as_user(), cwd=str(deep))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), str(self.user / "aos"))

    def test_no_clone_found_errors(self):
        r = run(["list"], env_extra=self.as_user())
        self.assertEqual(r.returncode, 15)
        self.assertIn(f"no .aos/ directory under {self.user / 'aos'}", r.stderr)

    def test_env_override_wins_over_the_default(self):
        self.seed_lockfile()
        (self.user / "aos" / ".aos").mkdir(parents=True)  # a household the default names
        r = run(["list"], env_extra=self.as_user(AOS_HOME=str(self.home)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("democap", r.stdout)

    def test_aos_home_without_dot_aos_exits_15_for_strict_and_soft_verbs(self):
        """PIN: the collision gate skipped an `$AOS_HOME` with no `.aos/` silently and went
        looking elsewhere — so it could report "clean" against a household nobody named.
        An explicit home is never a fallthrough, for the gate or for anything else."""
        cap = self.cap("democap", ["democap"])        # inside a real household, too
        (self.user / "aos" / ".aos").mkdir(parents=True)
        env = self.as_user(AOS_HOME=str(self.bare("not-a-household")))
        r = run(["list"], env_extra=env)
        self.assertEqual(r.returncode, 15, r.stdout + r.stderr)
        r = run(["skills", str(cap), "--check"], env_extra=env)
        self.assertEqual(r.returncode, 15, r.stdout + r.stderr)
        self.assertIn("not-a-household", r.stderr)

    def test_collision_found_when_cwd_is_outside_the_household(self):
        """PIN: on a real machine the agent's cwd is the harness workspace, not the
        household, and no documented invocation passes --home. Resolving from cwd alone
        made `--check` skip the household and lockfile sources and still say "clean" — a
        silent no-op in the one gate that stops an overwrite. The household is `~/aos` by
        default, so the gate checks it whatever the cwd."""
        household = self.user / "aos"
        (household / ".aos").mkdir(parents=True)
        write_cap(household, "othercap", ["othercap", "sort"], prefix="democap-",
                  root="personal")
        cap = write_cap(household, "democap", ["democap", "sort"])
        r = run(["skills", str(cap), "--check"], env_extra=self.as_user(),
                cwd=str(self.bare("elsewhere3")))
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("othercap", r.stderr)


class SkillNameTest(unittest.TestCase):
    """`skills` — the installed name (§2.5) and the collision gate. Mirrors
    `aos_cap.names`. The shipped identity is the COMPUTED name, so that is what carries
    the Agent Skills limits and what every source is compared against."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def cap(self, cap_id, skills, **kw):
        return write_cap(self.home, cap_id, skills, **kw)

    def write_lock(self, installs):
        (self.home / ".aos" / "installs.lock.yaml").write_text(
            "version: 1\ninstalls:\n" + "".join(
                f"  {cap}:\n    version: 1.0.0\n    links:\n" + "".join(
                    f"      {k}: {{target: {v}, agent: main}}\n"
                    for k, v in entry["links"].items())
                for cap, entry in installs.items()))

    def skills(self, cap, *extra):
        return run(["--home", str(self.home), "skills", str(cap), *extra])

    def names(self, cap, *extra):
        r = self.skills(cap, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {line.split("\t")[0]: line.split("\t")[1]
                for line in r.stdout.strip().split("\n") if "\t" in line}

    # -- the algorithm -----------------------------------------------------
    def test_prefix_defaults_to_capability_id(self):
        cap = self.cap("democap", ["democap", "sort"])
        self.assertEqual(self.names(cap), {"democap": "democap", "sort": "democap-sort"})

    def test_declared_prefix_wins(self):
        cap = self.cap("democap", ["democap", "sort"], prefix="demo-")
        self.assertEqual(self.names(cap)["sort"], "demo-sort")

    def test_entry_skill_installs_verbatim(self):
        cap = self.cap("democap", ["democap"], prefix="demo-")
        self.assertEqual(self.names(cap)["democap"], "democap")

    def test_already_prefixed_id_is_not_double_prefixed(self):
        cap = self.cap("democap", ["democap", "demo-sort"], prefix="demo-")
        self.assertEqual(self.names(cap)["demo-sort"], "demo-sort")

    def test_empty_prefix_falls_back_to_default(self):
        # `skill_prefix: ""` means absent, not malformed.
        cap = self.cap("democap", ["democap", "sort"], prefix='""')
        self.assertEqual(self.names(cap)["sort"], "democap-sort")

    def test_json_reports_prefix_and_rows(self):
        cap = self.cap("democap", ["democap", "sort"], prefix="demo-")
        r = self.skills(cap, "--json")
        data = json.loads(r.stdout)
        self.assertEqual(data["skill_prefix"], "demo-")
        self.assertEqual([s["installed_name"] for s in data["skills"]],
                         ["democap", "demo-sort"])

    def test_relative_capability_dir_works(self):
        """`aos-cap skills .` from inside the capability — the contract's commands are
        written with <cap-dir> paths, so a relative one must not break the id check."""
        cap = self.cap("democap", ["democap", "sort"])
        r = run(["--home", str(self.home), "skills", "."], cwd=str(cap))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("democap-sort", r.stdout)

    # -- name validation, against the INSTALLED name -----------------------
    def test_malformed_prefix_rejected(self):
        cap = self.cap("democap", ["democap"], prefix="Demo_")
        r = self.skills(cap)
        self.assertEqual(r.returncode, 12)
        self.assertIn("skill_prefix", r.stderr)

    def test_prefix_without_trailing_hyphen_rejected(self):
        cap = self.cap("democap", ["democap"], prefix="demo")
        self.assertEqual(self.skills(cap).returncode, 12)

    def test_over_long_installed_name_rejected(self):
        long_id = "a" + "-very" * 14          # id ok alone, too long once prefixed
        cap = self.cap("democap", ["democap", long_id])
        r = self.skills(cap)
        self.assertEqual(r.returncode, 12)
        self.assertIn("max 64", r.stderr)

    def test_reserved_word_in_installed_name_rejected(self):
        cap = self.cap("democap", ["democap", "claude-sync"])
        r = self.skills(cap)
        self.assertEqual(r.returncode, 12)
        self.assertIn("reserved", r.stderr)

    # -- the collision gate says no (exit 17) ------------------------------
    def test_collision_with_another_household_capability(self):
        self.cap("othercap", ["othercap", "sort"], prefix="democap-", root="personal")
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check")
        self.assertEqual(r.returncode, 17)
        self.assertIn("democap-sort", r.stderr)
        self.assertIn("othercap", r.stderr)

    def test_collision_inside_one_capability(self):
        """The entry skill's name, reached a second time through the prefix."""
        cap = self.cap("work-tracker", ["work-tracker", "tracker"], prefix="work-")
        r = self.skills(cap, "--check")
        self.assertEqual(r.returncode, 17)
        self.assertIn("itself", r.stderr)

    def test_collision_with_a_lockfile_link(self):
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        self.write_lock({"othercap": {"links": {
            str(harness / "democap-sort"): "/elsewhere/skills/democap-sort"}}})
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check")
        self.assertEqual(r.returncode, 17)
        self.assertIn("othercap", r.stderr)

    def test_collision_with_a_skill_already_in_the_harness(self):
        harness = self.home / "harness" / "skills"
        (harness / "democap-sort").mkdir(parents=True)
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 17)
        self.assertIn("already in the harness", r.stderr)

    def test_flat_harness_skill_file_also_collides(self):
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        (harness / "democap-sort.md").write_text("flat form\n")
        cap = self.cap("democap", ["democap", "sort"])
        self.assertEqual(self.skills(cap, "--check", "--harness-skills",
                                     str(harness)).returncode, 17)

    def test_a_skill_merely_MENTIONING_the_origin_key_is_not_claimed_as_ours(self):
        """PIN: the collision gate falls back to provenance when the lockfile is lost, and
        the old test was `ORIGIN_KEY in text` — a substring, so a skill whose PROSE
        discussed the tag read as aos-installed. That hands a stranger's name to an
        install that should have stopped at exit 17."""
        cap = self.cap("democap", ["democap"])
        harness = self.home / "harness-skills"
        stranger = harness / "democap"
        stranger.mkdir(parents=True)
        (stranger / "SKILL.md").write_text(
            "---\nname: democap\ndescription: Not ours. Use when nothing.\n---\n"
            "This document explains what metadata.aos.origin means. It carries no such key.\n")
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 17, f"expected a collision, got:\n{r.stdout}{r.stderr}")

    def test_another_capabilitys_flat_form_link_still_collides(self):
        """PIN: the mirror of the flat-form exemption test — a flat-form link owned by
        someone ELSE must still be seen as a claim, so all three comparison sites have to
        agree on stems."""
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        self.write_lock({"othercap": {"links": {
            str(harness / "democap-sort.md"): "/elsewhere/skills/democap-sort.md"}}})
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check")
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("othercap", r.stderr)

    def test_a_stranger_still_blocks_when_the_lockfile_is_lost(self):
        """PIN: the other half of the provenance fallback — it exempts our renders, not
        every name in the directory."""
        harness = self.home / "harness" / "skills"
        (harness / "democap-sort").mkdir(parents=True)
        (harness / "democap-sort" / "SKILL.md").write_text(
            "---\nname: democap-sort\ndescription: someone else got here first.\n---\nb\n")
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)

    # -- the gate says yes, for the right reason ---------------------------
    def test_clean_check_reports_unclaimed(self):
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("clean: 2 skill names unclaimed", r.stdout)

    def test_reinstall_over_our_own_links_is_clean(self):
        harness = self.home / "harness" / "skills"
        (harness / "democap-sort").mkdir(parents=True)
        self.write_lock({"democap": {"links": {
            str(harness / "democap-sort"): "/elsewhere/skills/democap-sort"}}})
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_non_skill_link_is_not_a_skill_name(self):
        # A linked script's basename is not a skill name.
        self.write_lock({"othercap": {"links": {
            "/h/scripts/democap-sort": "/elsewhere/scripts/democap-sort"}}})
        cap = self.cap("democap", ["democap", "sort"])
        self.assertEqual(self.skills(cap, "--check").returncode, 0)

    def test_malformed_neighbour_does_not_block_the_check(self):
        broken = self.home / "personal" / "capabilities" / "broken"
        broken.mkdir(parents=True)
        (broken / "CAPABILITY.md").write_text("not frontmatter at all\n")
        cap = self.cap("democap", ["democap", "sort"])
        self.assertEqual(self.skills(cap, "--check").returncode, 0)

    def test_readme_in_a_flat_skills_dir_is_not_a_skill(self):
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        (harness / "README.md").write_text("what lives here\n")
        cap = self.cap("readme", ["readme"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_reinstall_over_our_own_flat_form_link_is_clean(self):
        """A harness that installs skills as skills/<name>.md records a link whose
        basename carries .md — it still has to match our own exemption."""
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        (harness / "democap-sort.md").write_text("flat form\n")
        self.write_lock({"democap": {"links": {
            str(harness / "democap-sort.md"): "/elsewhere/skills/democap-sort.md"}}})
        cap = self.cap("democap", ["democap", "sort"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_lost_lockfile_does_not_block_reinstall(self):
        """PIN: .aos/ is machine-local and gitignored. If it is lost, a gate that trusted
        it alone would see our own installed skills as strangers and refuse every
        re-install — turning a recoverable state into a stuck one. Provenance answers
        instead."""
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        cap = self.cap("democap", ["democap", "sort"])
        render = self.home / "personal" / "capabilities" / "democap" / "skills" / "democap-sort"
        render.mkdir(parents=True)
        (render / "SKILL.md").write_text(
            "---\nname: democap-sort\ndescription: d. Use when.\n"
            "metadata:\n  aos:\n    origin: democap@1.0.0\n---\nb\n")
        (harness / "democap-sort").symlink_to(render)
        # no lockfile entry at all — the household knows nothing about this install
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_clean_report_names_the_sources_it_could_not_check(self):
        """PIN: a skipped source must never be indistinguishable from an empty one."""
        lone = Path(self.tmp.name) / "lone" / "lonecap"
        (lone / "skills" / "lonecap").mkdir(parents=True)
        (lone / "CAPABILITY.md").write_text(
            "---\nid: lonecap\nversion: 1.0.0\ntags: [infra]\nsummary: No household.\n"
            "---\nbody\n")
        (lone / "README.md").write_text("# lonecap\n")
        (lone / "skills" / "lonecap" / "SKILL.md").write_text(SKILL_MD.format(name="lonecap"))
        r = run(["skills", str(lone), "--check"])    # no --home, and no ~/aos either
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("NO HOUSEHOLD RESOLVED", r.stdout)
        self.assertIn("NO --harness-skills GIVEN", r.stdout)

    def test_a_dot_aos_without_capability_roots_is_not_a_household(self):
        """PIN: a resolved root holding a `.aos/` is not proof of a household — `~/aos/.aos/`
        exists as soon as `aos-cap init` has run, before anything is cloned beside it. So
        checking a kit clone printed "checked: household ~/aos" after consulting a
        household with zero capabilities in it — a clean-looking gate that checked
        nothing. The report must say the source was skipped, which is the same discipline
        as the test above."""
        user = Path(self.tmp.name) / "user"
        (user / "aos" / ".aos").mkdir(parents=True)
        # The capability sits in a plain kit clone, not under ~/aos/{upstream,personal}/.
        cap = write_cap(Path(self.tmp.name) / "work", "lonecap", ["lonecap"], root="clone")
        r = run(["skills", str(cap), "--check"], env_extra={"HOME": str(user)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"{user / 'aos'} HOLDS A .aos/ BUT NO upstream/ OR personal/", r.stdout)
        self.assertNotIn(f"checked: household {user / 'aos'} (", r.stdout)

    def test_clean_report_names_the_sources_it_did_check(self):
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        cap = self.cap("democap", ["democap"])
        r = self.skills(cap, "--check", "--harness-skills", str(harness))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("household", r.stdout)
        self.assertIn("1 harness skills dir", r.stdout)

    # -- bad input ---------------------------------------------------------
    def test_bad_harness_skills_arg_is_a_generic_error(self):
        cap = self.cap("democap", ["democap"])
        r = self.skills(cap, "--check", "--harness-skills", str(self.home / "nope"))
        self.assertEqual(r.returncode, 1)


class AgentNameTest(unittest.TestCase):
    """`agents` — the agent half of §2.5 identity, and its collision gate.

    Same hazard as skills, one directory over: harnesses keep agents in a flat per-harness
    namespace (`~/.hermes/profiles/<name>/`, `~/.claude/agents/<name>.md`), so two
    capabilities shipping `archiver` silently override each other. The gate is deliberately
    two of three sources — enumerating the harness's existing agents needs a listing command
    per cheat-sheet — and the report has to SAY which source it skipped, which is what
    `test_agent_check_names_the_source_it_could_not_check` pins."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def cap(self, cap_id, skills, **kw):
        return write_cap(self.home, cap_id, skills, **kw)

    def write_lock(self, installs):
        (self.home / ".aos" / "installs.lock.yaml").write_text(
            "version: 1\ninstalls:\n" + "".join(
                f"  {cap}:\n    version: 1.0.0\n    links:\n" + "".join(
                    f"      {k}: {{target: {v}, agent: main}}\n"
                    for k, v in entry["links"].items())
                for cap, entry in installs.items()))

    def agents(self, cap, *extra):
        return run(["--home", str(self.home), "agents", str(cap), *extra])

    def names(self, cap, *extra):
        r = self.agents(cap, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {line.split("\t")[0]: line.split("\t")[1]
                for line in r.stdout.strip().split("\n") if "\t" in line}

    # -- the algorithm -----------------------------------------------------
    def test_agent_installed_name_takes_the_capability_prefix(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver"])
        self.assertEqual(self.names(cap), {"archiver": "kb-archiver"})

    def test_agent_prefix_defaults_to_the_capability_id(self):
        cap = self.cap("democap", ["democap"], agents=["archiver"])
        self.assertEqual(self.names(cap)["archiver"], "democap-archiver")

    def test_a_capability_with_no_agents_is_clean(self):
        """The common case — most capabilities ship none — and it must not be an error."""
        cap = self.cap("democap", ["democap"])
        r = self.agents(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_agent_json_reports_the_mapping(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver", "router"])
        r = self.agents(cap, "--json")
        data = json.loads(r.stdout)
        self.assertEqual(data["capability"], "kbc")
        self.assertEqual(data["skill_prefix"], "kb-")
        self.assertEqual([(a["id"], a["installed_name"]) for a in data["agents"]],
                         [("archiver", "kb-archiver"), ("router", "kb-router")])

    # -- the gate says yes -------------------------------------------------
    def test_agent_check_clean_reports_unclaimed(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver"])
        r = self.agents(cap, "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("clean: 1 agent name unclaimed", r.stdout)

    def test_agent_check_names_the_source_it_could_not_check(self):
        """PIN: the gate covers two of three sources on purpose — `--harness-agents` would
        need a new enumeration command in each of the five cheat-sheets for a source no
        shipped capability collides on. What is NOT optional is saying so: `names.py`'s own
        rule is that a skipped source must never be indistinguishable from an empty one."""
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver"])
        r = self.agents(cap, "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("NO --harness-agents SUPPORTED YET", r.stdout)
        self.assertIn("household", r.stdout)

    # -- the gate says no (exit 17) ----------------------------------------
    def test_agent_collision_with_another_household_capability(self):
        self.cap("othercap", ["othercap"], prefix="kb-", agents=["archiver"],
                 root="personal")
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver"])
        r = self.agents(cap, "--check")
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("kb-archiver", r.stderr)
        self.assertIn("othercap", r.stderr)

    def test_agent_collision_with_a_lockfile_link(self):
        harness = self.home / "harness" / "skills"
        harness.mkdir(parents=True)
        self.write_lock({"othercap": {"links": {
            str(harness / "kb-archiver"): "/elsewhere/skills/kb-archiver"}}})
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver"])
        r = self.agents(cap, "--check")
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("othercap", r.stderr)

    def test_agent_collision_inside_one_capability(self):
        """Two agent ids, one computed name: `archiver` prefixes to `kb-archiver`, and
        `kb-archiver` is never double-prefixed — so the pair collides with itself."""
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["archiver", "kb-archiver"])
        r = self.agents(cap, "--check")
        self.assertEqual(r.returncode, 17, r.stdout + r.stderr)
        self.assertIn("itself", r.stderr)

    # -- name validation, against the INSTALLED name -----------------------
    def test_over_long_agent_installed_name_rejected(self):
        long_id = "a" + "-very" * 14          # fits alone, too long once prefixed
        cap = self.cap("democap", ["democap"], agents=[long_id])
        r = self.agents(cap)
        self.assertEqual(r.returncode, 12, r.stdout + r.stderr)
        self.assertIn("max 64", r.stderr)

    def test_reserved_word_in_agent_installed_name_rejected(self):
        cap = self.cap("democap", ["democap"], agents=["claude-router"])
        r = self.agents(cap)
        self.assertEqual(r.returncode, 12, r.stdout + r.stderr)
        self.assertIn("reserved", r.stderr)


class RenderTest(unittest.TestCase):
    """`render` — the one verb that materializes a skill. Mirrors `commands/render.py`:
    the copy, the frontmatter stamp, and the guards on `--out`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.out = Path(self.tmp.name) / "renders"

    def tearDown(self):
        self.tmp.cleanup()

    def cap(self, cap_id, skills, **kw):
        return write_cap(self.home, cap_id, skills, **kw)

    def origin(self, skill_md):
        """The provenance stamp, read as YAML. Deliberately not a substring check: the
        whole point of `metadata.aos` is that it is structured data, and an assertIn would
        pass on the string appearing anywhere — including in prose."""
        fm = yaml.safe_load(skill_md.read_text().split("---", 2)[1])
        return ((fm or {}).get("metadata") or {}).get("aos", {}).get("origin")

    def render(self, cap, skill, *extra, out=None):
        return run(["render", str(cap), skill, "--out", str(out or self.out), *extra])

    # -- the happy path ----------------------------------------------------
    def test_render_lands_under_the_installed_name(self):
        cap = self.cap("democap", ["democap", "sort"])
        r = self.render(cap, "sort")
        self.assertEqual(r.returncode, 0, r.stderr)
        rendered = self.out / "democap-sort" / "SKILL.md"
        self.assertTrue(rendered.is_file())
        self.assertIn("name: democap-sort", rendered.read_text())
        self.assertEqual(self.origin(rendered), "democap@1.0.0")

    def test_render_carries_bundled_assets(self):
        cap = self.cap("democap", ["democap", "sort"])
        (cap / "skills" / "sort" / "reference").mkdir()
        (cap / "skills" / "sort" / "reference" / "deep.md").write_text("depth\n")
        self.render(cap, "sort")
        self.assertEqual((self.out / "democap-sort" / "reference" / "deep.md").read_text(),
                         "depth\n")

    def test_render_preserves_mod_slots(self):
        # render is mechanical: overlay slots are resolved by the harness agent, not here.
        cap = self.cap("democap", ["democap", "sort"])
        skill = cap / "skills" / "sort" / "SKILL.md"
        skill.write_text(skill.read_text() + "Confirm with {{mod: confirm_style}}.\n")
        self.render(cap, "sort")
        self.assertIn("{{mod: confirm_style}}",
                      (self.out / "democap-sort" / "SKILL.md").read_text())

    def test_render_is_idempotent(self):
        cap = self.cap("democap", ["democap", "sort"])
        self.render(cap, "sort")
        first = (self.out / "democap-sort" / "SKILL.md").read_text()
        r = self.render(cap, "sort", "--force")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.out / "democap-sort" / "SKILL.md").read_text(), first)

    def test_render_never_inherits_a_stale_origin_tag(self):
        cap = self.cap("democap", ["democap", "sort"])
        skill = cap / "skills" / "sort" / "SKILL.md"
        skill.write_text(skill.read_text().replace(
            "---\nbody", "metadata:\n  aos:\n    origin: someoneelse@9.9.9\n---\nbody"))
        self.render(cap, "sort")
        rendered = self.out / "democap-sort" / "SKILL.md"
        self.assertNotIn("someoneelse", rendered.read_text())
        self.assertEqual(self.origin(rendered), "democap@1.0.0")

    def test_render_merges_the_stamp_into_an_existing_metadata_block(self):
        """PIN: `metadata` is the Agent Skills spec's own extension hatch, so a skill may
        already carry harness-specific keys there. Stamping ours must merge, never clobber
        — the old line-based writer appended a top-level key and could not see a sibling
        at all."""
        cap = self.cap("democap", ["democap", "sort"])
        skill = cap / "skills" / "sort" / "SKILL.md"
        skill.write_text(skill.read_text().replace(
            "---\nbody", "metadata:\n  hermes:\n    profile: aos-test\n---\nbody"))
        r = self.render(cap, "sort")
        self.assertEqual(r.returncode, 0, r.stderr)
        fm = yaml.safe_load((self.out / "democap-sort" / "SKILL.md").read_text().split("---", 2)[1])
        self.assertEqual(fm["metadata"]["aos"]["origin"], "democap@1.0.0")
        self.assertEqual(fm["metadata"]["hermes"]["profile"], "aos-test")

    # -- refusals ----------------------------------------------------------
    def test_render_refuses_to_clobber_without_force(self):
        cap = self.cap("democap", ["democap", "sort"])
        self.render(cap, "sort")
        r = self.render(cap, "sort")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--force", r.stderr)

    def test_render_destination_that_is_a_file_errors_cleanly(self):
        cap = self.cap("democap", ["democap", "sort"])
        self.out.mkdir()
        (self.out / "democap-sort").write_text("a file sits where the render goes\n")
        r = self.render(cap, "sort")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)

    def test_render_destination_that_is_a_symlink_errors_cleanly(self):
        cap = self.cap("democap", ["democap", "sort"])
        self.out.mkdir()
        target = Path(self.tmp.name) / "someone-elses-dir"
        target.mkdir()
        (self.out / "democap-sort").symlink_to(target)
        r = self.render(cap, "sort", "--force")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(target.is_dir())      # never rmtree'd through the link

    def test_render_into_the_packages_own_skills_dir_is_refused(self):
        """PIN, and the destructive case — not a corner case: a capability that
        `capability-build` or `capability-import` wrote lives in
        `personal/capabilities/<id>/`, which is exactly where the install and upgrade
        skills said to render before 0.7.0 — so `--out <pkg>/skills` fired on that
        capability's FIRST upgrade. rmtree runs before copytree, so the user's hand-written skill and its
        whole reference/ tree are deleted and then the copy dies on the source it just
        removed. Refuse before touching anything."""
        cap = self.cap("democap", ["democap", "sort"])
        precious = cap / "skills" / "democap" / "reference" / "deep.md"
        precious.parent.mkdir(parents=True, exist_ok=True)
        precious.write_text("irreplaceable hand-written content\n")
        entry = cap / "skills" / "democap" / "SKILL.md"
        before = entry.read_text()

        r = self.render(cap, "democap", "--force", out=cap / "skills")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)          # not an unhandled FileNotFoundError
        self.assertIn("inside the package", r.stderr)
        # the whole point: the source survived
        self.assertTrue(precious.is_file(), "reference/ tree was destroyed")
        self.assertEqual(precious.read_text(), "irreplaceable hand-written content\n")
        self.assertEqual(entry.read_text(), before)

        # and a render to a genuinely separate root still works
        self.assertEqual(self.render(cap, "democap").returncode, 0)

    def test_render_of_a_non_entry_skill_into_the_package_is_refused_too(self):
        """PIN, the second half of the same defect, which a narrower guard misses. A
        non-entry skill renders to `<prefix><id>`, so `skills/sort` -> `skills/democap-sort`
        never touches the source — but it plants a second on-disk skill nothing declares,
        and every later manifest/skills/render on that capability then fails exit 12. The
        install that created it can no longer be upgraded or removed."""
        cap = self.cap("democap", ["democap", "sort"])
        r = self.render(cap, "sort", out=cap / "skills")
        self.assertEqual(r.returncode, 1)
        self.assertIn("inside the package", r.stderr)
        self.assertFalse((cap / "skills" / "democap-sort").exists())
        # the manifest the guard was protecting still validates
        self.assertEqual(run(["manifest", str(cap)]).returncode, 0)

    def test_render_to_the_package_root_is_refused(self):
        """PIN: `--out <pkg>` puts the render beside CAPABILITY.md rather than under
        skills/. It destroys nothing and does not brick the manifest, so it is the mildest
        case — but it is still litter inside a package the user owns, and no skill ever
        asks for it. Refusing keeps the rule simple enough to state: --out lives outside."""
        cap = self.cap("democap", ["democap"])
        r = self.render(cap, "democap", "--force", out=cap)
        self.assertEqual(r.returncode, 1)
        self.assertIn("inside the package", r.stderr)

    def test_render_unknown_skill_errors(self):
        cap = self.cap("democap", ["democap"])
        r = self.render(cap, "ghost")
        self.assertEqual(r.returncode, 14)

    # -- agent-private skills and `--agent` --------------------------------
    def agent_cap(self):
        cap = self.cap("democap", ["democap", "sort"], agents=["archiver"], prefix="demo-")
        agent = cap / "agents" / "archiver"
        (agent / "AGENTS.md").write_text(
            "---\nmodel_class: balanced\nx-note: keep\n---\n"
            "You are the archiver. Load {{skill: sort}}; hand off to {{agent: archiver}}. "
            "{{mod: tone}}\n")
        (agent / "job.md").write_text("Run {{skill: tidy}}.\n")
        write_private_skill(cap, "archiver", "tidy")
        return cap

    def test_render_finds_an_agent_private_skill(self):
        cap = self.agent_cap()
        r = self.render(cap, "tidy")
        self.assertEqual(r.returncode, 0, r.stderr)
        rendered = self.out / "demo-tidy" / "SKILL.md"
        self.assertIn("name: demo-tidy", rendered.read_text())
        self.assertEqual(self.origin(rendered), "democap@1.0.0")

    def agent_render(self, cap, *extra, out=None, agent="archiver"):
        return run(["render", str(cap), "--agent", agent, "--out", str(out or self.out),
                    *extra])

    def test_render_agent_writes_the_agent_folder_without_its_skills(self):
        cap = self.agent_cap()
        r = self.agent_render(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        dest = self.out / "archiver"                  # the agent id, not the installed name
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["AGENTS.md", "job.md"])
        self.assertFalse((dest / "skills").exists())

    def test_render_agent_resolves_slots_and_leaves_frontmatter_alone(self):
        cap = self.agent_cap()
        self.agent_render(cap)
        text = (self.out / "archiver" / "AGENTS.md").read_text()
        self.assertEqual(
            text, "---\nmodel_class: balanced\nx-note: keep\n---\n"
                  "You are the archiver. Load demo-sort; hand off to demo-archiver. "
                  "{{mod: tone}}\n")
        self.assertNotIn("origin", text)
        self.assertEqual((self.out / "archiver" / "job.md").read_text(), "Run demo-tidy.\n")

    def test_render_agent_refuses_to_clobber_without_force(self):
        cap = self.agent_cap()
        self.agent_render(cap)
        r = self.agent_render(cap)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--force", r.stderr)
        self.assertEqual(self.agent_render(cap, "--force").returncode, 0)

    def test_render_agent_with_a_dangling_slot_exits_18_and_leaves_nothing(self):
        cap = self.agent_cap()
        (cap / "agents" / "archiver" / "job.md").write_text("Run {{skill: ghost}}.\n")
        r = self.agent_render(cap)
        self.assertEqual(r.returncode, 18, r.stdout + r.stderr)
        self.assertFalse((self.out / "archiver").exists())

    def test_render_agent_into_the_package_is_refused(self):
        cap = self.agent_cap()
        r = self.agent_render(cap, "--force", out=cap / "agents")
        self.assertEqual(r.returncode, 1)
        self.assertIn("inside the package", r.stderr)
        self.assertTrue((cap / "agents" / "archiver" / "AGENTS.md").is_file())

    def test_render_agent_out_inside_the_household_must_be_the_capabilitys_stage(self):
        cap = self.agent_cap()
        home = ["--home", str(self.home)]
        bad = self.home / "rendered" / "democap" / "agents"
        r = run([*home, "render", str(cap), "--agent", "archiver", "--out", str(bad)])
        self.assertEqual(r.returncode, 24, r.stderr)
        stage = self.home / "rendered" / ".staging" / "democap" / "agents"
        r = run([*home, "render", str(cap), "--agent", "archiver", "--out", str(stage)])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((stage / "archiver" / "AGENTS.md").is_file())

    def test_render_needs_exactly_one_of_skill_or_agent(self):
        cap = self.agent_cap()
        for args in (["render", str(cap), "--out", str(self.out)],
                     ["render", str(cap), "sort", "--agent", "archiver",
                      "--out", str(self.out)]):
            r = run(args)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("exactly one", r.stderr)

    def test_render_unknown_agent_errors(self):
        cap = self.agent_cap()
        self.assertEqual(self.agent_render(cap, agent="ghost").returncode, 14)


class HarnessTest(unittest.TestCase):
    """`harness set|show` — the record of the harness `aos-session` drives — and the render,
    which ships every cheat-sheet and needs no record."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.bin = root / "bin"
        self.bin.mkdir()
        fake = self.bin / "fakeharness"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        self.sheet = root / "harness-fake.md"
        self.sheet.write_text("---\nharness: fake\nmapping:\n  session:\n"
                              "    primitive: a session\n"
                              "    open: fakeharness chat -c <title> --file <file>\n---\n# Fake\n")
        self.out = root / "renders"

    def tearDown(self):
        self.tmp.cleanup()

    def harness(self, *args, path=None):
        env = {"PATH": str(self.bin)} if path is None else {"PATH": path}
        return run(["--home", str(self.home), "harness", *args], env_extra=env)

    def test_set_records_harness_sheet_and_absolute_cli(self):
        r = self.harness("set", "fake", "--source", str(self.sheet))
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = yaml.safe_load((self.home / ".aos" / "harness.yml").read_text())
        self.assertEqual(rec["harness"], "fake")
        self.assertTrue(rec["sheet"].endswith("reference/harness-fake.md"))
        # The CLI is recorded as an absolute path, so a caller with a reduced PATH still
        # reaches the harness — the drift shape of the 2026-10-19 incident.
        self.assertEqual(rec["cli"], str(self.bin / "fakeharness"))

    def test_set_without_the_cli_on_path_records_none_and_says_so(self):
        r = self.harness("set", "fake", "--source", str(self.sheet), path="")
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = yaml.safe_load((self.home / ".aos" / "harness.yml").read_text())
        self.assertIsNone(rec["cli"])
        self.assertIn("aos-session cannot run", r.stdout)

    def test_set_rejects_a_bad_runtime_id(self):
        r = self.harness("set", "Bad Name")
        self.assertEqual(r.returncode, 1)

    def test_show_without_a_record_exits_20(self):
        r = self.harness("show")
        self.assertEqual(r.returncode, 20)
        self.assertIn("harness set", r.stderr)

    def test_set_defaults_the_sheet_to_the_rendered_lifecycle_render(self):
        r = self.harness("set", "fake", "--source", str(self.sheet))
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = yaml.safe_load((self.home / ".aos" / "harness.yml").read_text())
        self.assertEqual(rec["sheet"], str(self.home / "rendered/capability-lifecycle/skills/"
                                           "capability-lifecycle/reference/harness-fake.md"))

    def test_render_keeps_every_sheet_and_needs_no_record(self):
        # One household can serve several harnesses (Hermes and Claude Code read the same
        # renders), so the render ships every sheet; only aos-session reads the record.
        cap = write_cap(self.home, "democap", ["democap"])
        ref = cap / "skills" / "democap" / "reference"
        ref.mkdir()
        for name in ("harness-a.md", "harness-b.md", "no-cheatsheet.md", "contract.md"):
            (ref / name).write_text(f"# {name}\n")
        r = run(["--home", str(self.home), "render", str(cap), "democap", "--out", str(self.out)])
        self.assertEqual(r.returncode, 0, r.stderr)
        kept = sorted(p.name for p in (self.out / "democap" / "reference").iterdir())
        self.assertEqual(kept, ["contract.md", "harness-a.md", "harness-b.md", "no-cheatsheet.md"])


class SlotTest(unittest.TestCase):
    """`{{skill:}}` / `{{agent:}}` slot resolution at render — mirrors `aos_cap.slots`.

    The defect this class exists for: an installed name is COMPUTED (`<skill_prefix><id>`),
    so prose that hardcodes one silently points at nothing the moment the prefix changes.
    Two probes proved nothing caught it — renaming a `skill_prefix` and corrupting a
    hardcoded name both left CI green. A slot fails loudly instead: exit 18."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.out = Path(self.tmp.name) / "renders"

    def tearDown(self):
        self.tmp.cleanup()

    def cap(self, cap_id, skills, **kw):
        return write_cap(self.home, cap_id, skills, **kw)

    def body(self, cap, skill, text):
        """Replace the skill body, keeping the frontmatter the render stamps."""
        path = cap / "skills" / skill / "SKILL.md"
        path.write_text(SKILL_MD.format(name=skill).replace("body\n", text))
        return path

    def render(self, cap, skill, *extra, out=None):
        return run(["render", str(cap), skill, "--out", str(out or self.out), *extra])

    def rendered(self, name, rel="SKILL.md"):
        return (self.out / name / rel).read_text()

    # -- resolution --------------------------------------------------------
    def test_slot_resolves_an_own_capability_skill(self):
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        self.body(cap, "kbc", "Hand off to {{skill: route}} when routing.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.rendered("kbc")
        self.assertIn("kb-route", text)
        self.assertNotIn("{{skill:", text)

    def test_agent_slot_takes_the_same_prefix_as_skills(self):
        # No second manifest field: §2.2's rule of two, and one prefix per capability is
        # what both flat namespaces want anyway.
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["keeper"])
        self.body(cap, "kbc", "Delegate to {{agent: keeper}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kb-keeper", self.rendered("kbc"))

    def test_cross_capability_slot_resolves_within_upstream(self):
        self.cap("kbc", ["kbc", "capture"], prefix="kb-", root="upstream")
        cap = self.cap("wt", ["wt"], root="upstream")
        self.body(cap, "wt", "Capture with {{skill: kbc/capture}}.\n")
        r = self.render(cap, "wt")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kb-capture", self.rendered("wt"))

    def test_cross_capability_slot_resolves_from_personal_into_upstream(self):
        """PIN: the two-root case. The lookup used to be `cap_dir.parent` — the SIBLING
        directory only — so a capability in `personal/` naming one in `upstream/` failed on
        a CORRECT reference. That is every capability `capability-build` writes: they live
        in personal/ and depend on kb in upstream/."""
        self.cap("kbc", ["kbc", "capture"], prefix="kb-", root="upstream")
        cap = self.cap("mine", ["mine"], root="personal")
        self.body(cap, "mine", "Capture with {{skill: kbc/capture}}.\n")
        r = self.render(cap, "mine")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kb-capture", self.rendered("mine"))

    def test_entry_skill_slot_is_never_double_prefixed(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-")
        self.body(cap, "kbc", "See {{skill: kbc}} for the map.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.rendered("kbc")
        self.assertIn("See kbc for the map.", text)
        self.assertNotIn("kb-kbc", text)

    def test_slots_in_reference_files_are_resolved_too(self):
        # Depth lives in a sibling `reference/`, so most prose that names a skill is there
        # rather than in SKILL.md — substituting only the entry file would miss the bulk.
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        ref = cap / "skills" / "kbc" / "reference"
        ref.mkdir()
        (ref / "deep.md").write_text("Routing is {{skill: route}}'s job.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kb-route", self.rendered("kbc", "reference/deep.md"))

    def test_mod_slots_still_survive_the_slot_pass(self):
        """The two halves of replacement are deliberately different: a `{{mod:}}` slot is
        left intact by contract (the agentic transform fills it), while a name slot that
        resolves to nothing is a hard failure."""
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        self.body(cap, "kbc", "Confirm with {{mod: confirm_style}} then {{skill: route}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.rendered("kbc")
        self.assertIn("{{mod: confirm_style}}", text)
        self.assertIn("kb-route", text)

    # -- the escape guard --------------------------------------------------
    def test_escaped_skill_slot_renders_as_a_literal(self):
        """PIN: capability-lifecycle documents the very syntax it is rendered by, so
        without an escape, installing it corrupts its own naming reference. The escaped
        form is neither substituted nor validated; an unescaped one in the same file
        still resolves, so the guard is a per-slot decision, not a per-file mode."""
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        self.body(cap, "kbc", "Write \\{{skill: route}}; it becomes {{skill: route}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.rendered("kbc").splitlines()[-1],
                         "Write {{skill: route}}; it becomes kb-route.")

    def test_escaped_agent_slot_renders_as_a_literal(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["keeper"])
        self.body(cap, "kbc", "Write \\{{agent: keeper}} to show the syntax.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("{{agent: keeper}}", self.rendered("kbc"))
        self.assertNotIn("kb-keeper", self.rendered("kbc"))

    def test_escaped_mod_slot_renders_as_a_literal(self):
        # One escape rule for every slot type, so an author holds one sentence: a
        # backslash before any {{...}} slot makes it a literal example.
        cap = self.cap("kbc", ["kbc"], prefix="kb-")
        self.body(cap, "kbc", "Write \\{{mod: confirm_style}} in prose.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Write {{mod: confirm_style}} in prose.", self.rendered("kbc"))

    def test_an_escaped_slot_naming_nothing_is_not_an_error(self):
        """The point of an example is that it names a placeholder. Validating escaped
        slots would make every documented sample a dangling reference."""
        cap = self.cap("kbc", ["kbc"], prefix="kb-")
        self.body(cap, "kbc", "e.g. \\{{skill: <id>}} or \\{{agent: ghostagent}} "
                              "or \\{{skill: ghostcap/ghost}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("{{skill: ghostcap/ghost}}", self.rendered("kbc"))

    # -- exit 18 -----------------------------------------------------------
    def test_unknown_skill_id_in_a_slot_exits_18(self):
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        self.body(cap, "kbc", "Hand off to {{skill: ghost}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 18, r.stdout + r.stderr)
        self.assertIn("ghost", r.stderr)
        self.assertIn("route", r.stderr)      # and says what IS declared

    def test_unknown_agent_id_in_a_slot_exits_18(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["keeper"])
        self.body(cap, "kbc", "Delegate to {{agent: ghostagent}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 18, r.stdout + r.stderr)
        self.assertIn("ghostagent", r.stderr)

    def test_unknown_capability_in_a_slot_exits_18(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-")
        self.body(cap, "kbc", "Capture with {{skill: ghostcap/capture}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 18, r.stdout + r.stderr)
        self.assertIn("ghostcap", r.stderr)

    def test_a_shadowed_capability_in_a_slot_resolves_in_the_same_root_first(self):
        """An id in both roots is no longer an error: the referencing capability's own
        root answers first, so an upstream package reads upstream's `kbc`."""
        self.cap("kbc", ["kbc", "capture"], prefix="kb-", root="upstream")
        self.cap("kbc", ["kbc", "capture"], prefix="mine-", root="personal")
        cap = self.cap("wt", ["wt"], root="upstream")
        self.body(cap, "wt", "Capture with {{skill: kbc/capture}}.\n")
        r = self.render(cap, "wt")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kb-capture", self.rendered("wt"))

    def test_a_private_skill_id_resolves_in_a_slot(self):
        cap = self.cap("kbc", ["kbc"], prefix="kb-", agents=["keeper"])
        write_private_skill(cap, "keeper", "tidy")
        self.body(cap, "kbc", "Tidy with {{skill: tidy}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kb-tidy", self.rendered("kbc"))

    def test_a_mod_only_personal_directory_is_not_a_shadow(self):
        """The contract's own caveat: `personal/capabilities/<id>/` exists for every
        capability the user has answers for — it is the mirrored overlay path. Only a
        directory holding a CAPABILITY.md is a package, or a shadow would be reported on
        every ordinary install."""
        self.cap("kbc", ["kbc", "capture"], prefix="kb-", root="upstream")
        overlay = self.home / "personal" / "capabilities" / "kbc"
        overlay.mkdir(parents=True)
        (overlay / "MOD.md").write_text("---\nonboarded_version: 1.0.0\n---\nanswers\n")
        cap = self.cap("wt", ["wt"], root="upstream")
        self.body(cap, "wt", "Capture with {{skill: kbc/capture}}.\n")
        r = self.render(cap, "wt")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kb-capture", self.rendered("wt"))

    def test_a_bare_clone_resolves_siblings_not_a_household_above_it(self):
        """`.aos/` is machine-local and sits at `~/` on any machine that has ever installed
        aos, so recognising a household by a marker above the package would make a bare kit
        clone (this repo's own flat `capabilities/`) resolve references into the user's real
        `personal/`. The clone resolves against its siblings instead."""
        self.cap("kbc", ["kbc", "capture"], prefix="decoy-", root="personal")
        # `root="clone"` is neither household root, so the package is in no household —
        # exactly the shape of `<repo>/capabilities/<id>` in a bare kit checkout.
        self.cap("kbc", ["kbc", "capture"], prefix="kb-", root="clone")
        wt = self.cap("wt", ["wt"], root="clone")
        self.body(wt, "wt", "Capture with {{skill: kbc/capture}}.\n")
        r = self.render(wt, "wt")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = self.rendered("wt")
        self.assertIn("kb-capture", text)          # the sibling's prefix
        self.assertNotIn("decoy-", text)           # never the household's

    def test_a_failed_slot_pass_leaves_no_partial_render(self):
        """The copy already landed when the slot pass runs. A half-substituted skill reads
        as complete to the next step (the diff gate, the symlink), so the failure has to be
        total — the directory goes away."""
        cap = self.cap("kbc", ["kbc", "route"], prefix="kb-")
        self.body(cap, "kbc", "Good: {{skill: route}}. Bad: {{skill: ghost}}.\n")
        r = self.render(cap, "kbc")
        self.assertEqual(r.returncode, 18, r.stdout + r.stderr)
        self.assertFalse((self.out / "kbc").exists(), "a partial render survived")


class McpTest(unittest.TestCase):
    """`mcps:` declarations, the derived `mcps` rows, the `mcps` verb and the
    `{{tool: <server>/<tool>}}` slot. Mirrors `aos_cap.mcps`, `aos_cap.sheets` and
    `aos_cap.slots`."""

    SHEET_REL = "capabilities/capability-lifecycle/skills/capability-lifecycle/reference"
    HERMES = ("---\nharness: hermes\nmapping:\n  mcp:\n    primitive: servers in config\n"
              "    tool_name: \"mcp__{server}__{tool}\"\n"
              "    sanitize: \"[^A-Za-z0-9_]\"\n---\n# Hermes\n")
    NANOBOT = ("---\nharness: nanobot\nmapping:\n  mcp:\n    primitive: tools.mcpServers\n"
               "    tool_name: \"mcp_{server}_{tool}\"\n---\n# Nanobot\n")
    NOTOOL = "---\nharness: codex\nmapping:\n  mcp:\n    support: unknown\n---\n# Codex\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.out = Path(self.tmp.name) / "renders"
        self.sheet("hermes", self.HERMES)
        self.sheet("nanobot", self.NANOBOT)
        self.sheet("codex", self.NOTOOL)

    def tearDown(self):
        self.tmp.cleanup()

    def sheet(self, runtime, text, root=None):
        d = (root or self.home / "upstream") / self.SHEET_REL
        d.mkdir(parents=True, exist_ok=True)
        (d / f"harness-{runtime}.md").write_text(text)

    def cap(self, cap_id="democap", mcps=None, agents=None, root="upstream", skills=None,
            **kw):
        """`mcps` is manifest-level YAML text; `agents` maps agent id -> its mcps YAML."""
        cap = write_cap(self.home, cap_id, skills or [cap_id], root=root, **kw)
        if mcps:
            mf = cap / "CAPABILITY.md"
            mf.write_text(mf.read_text().replace("\n---\n#", f"\nmcps:\n{mcps}---\n#", 1))
        for a, text in (agents or {}).items():
            write_agent(cap, a, front=f"model_class: balanced\nmcps:\n{text}")
        return cap

    def manifest(self, cap):
        return run(["--home", str(self.home), "manifest", str(cap)])

    def data(self, cap):
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def rejected(self, cap, *needles):
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 12, r.stdout + r.stderr)
        for n in needles:
            self.assertIn(n, r.stderr)

    # -- declaration -------------------------------------------------------
    def test_a_url_server_is_valid(self):
        cap = self.cap(mcps="  docs-search:\n    url: \"https://x/${PORT}/{{mod: path}}\"\n"
                            "    headers: {Authorization: 'Bearer ${TOKEN}'}\n    auth: oauth\n")
        row = self.data(cap)["mcps"][0]
        self.assertEqual(row["name"], "docs-search")
        self.assertEqual(row["definition"]["url"], "https://x/${PORT}/{{mod: path}}")

    def test_a_command_server_is_valid(self):
        cap = self.cap(mcps="  local:\n    command: <aos_home>/bin/srv\n"
                            "    args: [--port, '1']\n    env: {KEY: '${KEY}'}\n")
        self.assertEqual(self.data(cap)["mcps"][0]["definition"]["args"], ["--port", "1"])

    def test_both_or_neither_of_url_and_command_is_rejected(self):
        self.rejected(self.cap(mcps="  a:\n    url: https://x\n    command: y\n"),
                      "mcps.a", "exactly one of")
        self.rejected(self.cap("c2", mcps="  a:\n    args: [x]\n"), "exactly one of")

    def test_an_unknown_key_is_rejected(self):
        self.rejected(self.cap(mcps="  a:\n    url: https://x\n    transport: sse\n"),
                      "mcps.a: unknown key 'transport'")

    def test_args_and_env_need_command_and_headers_and_auth_need_url(self):
        self.rejected(self.cap(mcps="  a:\n    url: https://x\n    args: [y]\n"),
                      "mcps.a: args only with command")
        self.rejected(self.cap("c2", mcps="  a:\n    url: https://x\n    env: {A: b}\n"),
                      "env only with command")
        self.rejected(self.cap("c3", mcps="  a:\n    command: x\n    headers: {A: b}\n"),
                      "headers only with url")
        self.rejected(self.cap("c4", mcps="  a:\n    command: x\n    auth: oauth\n"),
                      "auth only with url")

    def test_value_types_are_checked(self):
        self.rejected(self.cap(mcps="  a:\n    command: x\n    args: [1]\n"),
                      "args must be a list of strings")
        self.rejected(self.cap("c2", mcps="  a:\n    command: x\n    env: {A: 1}\n"),
                      "env must map names to strings")
        self.rejected(self.cap("c3", mcps="  a:\n    url: [x]\n"), "url must be a string")

    def test_a_bad_server_name_is_rejected(self):
        self.rejected(self.cap(mcps="  Bad_Name:\n    url: https://x\n"), "Bad_Name")

    def test_an_underscore_in_a_server_name_is_accepted(self):
        rows = self.data(self.cap(mcps="  docs_ro:\n    url: https://x\n"))["mcps"]
        self.assertEqual([r["name"] for r in rows], ["docs_ro"])

    def test_a_bad_auth_value_is_rejected(self):
        self.rejected(self.cap(mcps="  a:\n    url: https://x\n    auth: basic\n"),
                      "auth must be 'oauth'")

    def test_a_definition_that_is_neither_mapping_nor_reference_is_rejected(self):
        self.rejected(self.cap(mcps="  a: just-text\n"), "mcps.a")

    def test_an_agent_level_server_is_validated_too(self):
        cap = self.cap(agents={"archiver": "  a:\n    url: https://x\n    args: [y]\n"})
        self.rejected(cap, "agents/archiver/AGENTS.md: mcps.a: args only with command")

    # -- references --------------------------------------------------------
    def provider(self, mcps="  search:\n    url: https://p/mcp\n", **kw):
        return self.cap("provcap", mcps=mcps, **kw)

    def test_a_reference_resolves_to_the_providers_definition(self):
        self.provider()
        cap = self.cap("mine", mcps="  search: provcap/search\n", root="personal")
        data = self.data(cap)
        self.assertEqual(data["mcps"], [
            {"name": "search", "agents": ["main"], "definition": {"url": "https://p/mcp"},
             "source": "provcap"}])
        self.assertEqual(data["requires"], ["provcap"])

    def test_a_reference_may_be_filed_under_another_local_name(self):
        self.provider()
        cap = self.cap("mine", mcps="  web: provcap/search\n")
        self.assertEqual(self.data(cap)["mcps"][0]["name"], "web")

    def test_an_unresolvable_reference_is_rejected(self):
        self.rejected(self.cap(mcps="  a: ghostcap/search\n"), "ghostcap")

    def test_a_reference_to_a_server_the_provider_does_not_declare_is_rejected(self):
        self.provider()
        self.rejected(self.cap("mine", mcps="  a: provcap/other\n"), "provcap", "other")

    def test_a_reference_to_an_agent_level_server_is_rejected(self):
        self.provider(mcps=None, agents={"archiver": "  hidden:\n    url: https://p\n"})
        self.rejected(self.cap("mine", mcps="  a: provcap/hidden\n"), "provcap", "hidden")

    def test_a_reference_to_the_own_capability_is_rejected(self):
        self.rejected(self.cap(mcps="  a:\n    url: https://x\n  b: democap/a\n"),
                      "names this capability")

    def test_a_reference_must_be_capability_slash_server(self):
        self.rejected(self.cap(mcps="  a: x/y/z\n"), "mcps.a")

    # -- derived rows ------------------------------------------------------
    def test_conflicting_definitions_for_one_name_are_rejected(self):
        cap = self.cap(mcps="  a:\n    url: https://x\n",
                       agents={"archiver": "  a:\n    url: https://y\n"})
        self.rejected(cap, "mcps.a", "declared twice")
        cap = self.cap("c2", agents={"one": "  a:\n    url: https://x\n",
                                     "two": "  a:\n    command: y\n"})
        self.rejected(cap, "mcps.a", "declared twice")

    def test_an_identical_declaration_repeated_is_merged(self):
        decl = "  a:\n    url: https://x\n"
        cap = self.cap(mcps=decl, agents={"zeta": decl, "archiver": decl})
        self.assertEqual(self.data(cap)["mcps"], [
            {"name": "a", "agents": ["main", "archiver", "zeta"],
             "definition": {"url": "https://x"}, "source": "democap"}])

    def test_agent_level_servers_go_to_that_agent_only(self):
        cap = self.cap(mcps="  m:\n    command: x\n",
                       agents={"archiver": "  z:\n    url: https://z\n"})
        rows = {r["name"]: r["agents"] for r in self.data(cap)["mcps"]}
        self.assertEqual(rows, {"m": ["main"], "z": ["archiver"]})

    def test_a_reference_repeated_on_agents_is_merged_and_requires_once(self):
        self.provider()
        cap = self.cap("mine", mcps="  search: provcap/search\n",
                       agents={"archiver": "  search: provcap/search\n"})
        data = self.data(cap)
        self.assertEqual(data["mcps"][0]["agents"], ["main", "archiver"])
        self.assertEqual(data["requires"], ["provcap"])

    def test_no_mcps_gives_an_empty_list(self):
        self.assertEqual(self.data(self.cap())["mcps"], [])

    # -- the verb ----------------------------------------------------------
    def mcps(self, cap, *extra):
        return run(["--home", str(self.home), "mcps", str(cap), *extra])

    def test_the_mcps_verb_prints_one_tab_separated_line_per_row(self):
        self.provider()
        cap = self.cap("mine", mcps="  search: provcap/search\n  loc:\n    command: srv\n",
                       agents={"archiver": "  z:\n    url: https://z\n"})
        r = self.mcps(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "loc\tmain\tsrv\tmine", "search\tmain\thttps://p/mcp\tprovcap",
            "z\tarchiver\thttps://z\tmine"])

    def test_the_mcps_verb_json(self):
        cap = self.cap(mcps="  a:\n    url: https://x\n")
        r = self.mcps(cap, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"capability": "democap", "mcps": [
            {"name": "a", "agents": ["main"], "definition": {"url": "https://x"},
             "source": "democap"}]})

    def test_the_mcps_verb_rejects_an_invalid_manifest(self):
        cap = self.cap(mcps="  a:\n    url: https://x\n    command: y\n")
        self.assertEqual(self.mcps(cap).returncode, 12)

    # -- the {{tool:}} slot ------------------------------------------------
    def slot_cap(self, text="Call {{tool: docs-search/find-page}}.\n", cap_id="democap",
                 **kw):
        kw.setdefault("mcps", "  docs-search:\n    url: https://x\n")
        cap = self.cap(cap_id, **kw)
        path = cap / "skills" / cap_id / "SKILL.md"
        path.write_text(SKILL_MD.format(name=cap_id).replace("body\n", text))
        return cap

    def render(self, cap, *extra, home=True):
        args = ["--home", str(self.home)] if home else []
        args += ["render", str(cap), cap.name, "--out", str(self.out), *extra]
        return run(args)

    def rendered(self, name="democap"):
        return (self.out / name / "SKILL.md").read_text()

    def record(self, runtime, sheet=None):
        rec = {"harness": runtime, "sheet": str(sheet or ""), "cli": None}
        (self.home / ".aos" / "harness.yml").write_text(yaml.safe_dump(rec))

    def test_the_tool_slot_resolves_with_harness_and_sanitizes_both_parts(self):
        r = self.render(self.slot_cap(), "--harness", "hermes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Call mcp__docs_search__find_page.", self.rendered())

    def test_the_tool_slot_without_sanitize_keeps_the_names(self):
        r = self.render(self.slot_cap(), "--harness", "nanobot")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Call mcp_docs-search_find-page.", self.rendered())

    def test_the_tool_slot_accepts_an_underscore_in_the_server_name(self):
        cap = self.slot_cap("Call {{tool: docs_ro/find}}.\n",
                            mcps="  docs_ro:\n    url: https://x\n")
        r = self.render(cap, "--harness", "hermes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Call mcp__docs_ro__find.", self.rendered())

    def test_the_tool_slot_uses_the_recorded_harness(self):
        self.record("hermes", self.home / "upstream" / self.SHEET_REL / "harness-hermes.md")
        r = self.render(self.slot_cap())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mcp__docs_search__find_page", self.rendered())

    def test_the_recorded_harness_falls_back_to_the_kit_sheet(self):
        self.record("hermes", self.home / "rendered" / "nope.md")
        r = self.render(self.slot_cap())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mcp__docs_search__find_page", self.rendered())

    def test_the_harness_option_wins_over_the_record(self):
        self.record("nanobot")
        r = self.render(self.slot_cap(), "--harness", "hermes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mcp__docs_search__find_page", self.rendered())

    def test_a_bare_kit_clone_serves_the_sheet_beside_the_capability(self):
        kit = Path(self.tmp.name) / "kit"
        self.sheet("hermes", self.HERMES, root=kit)
        cap = kit / "capabilities" / "democap"
        (cap / "skills" / "democap").mkdir(parents=True)
        (cap / "CAPABILITY.md").write_text(
            "---\nid: democap\nversion: 1.0.0\ntags: [usecase]\nsummary: s.\n"
            "mcps:\n  docs-search:\n    url: https://x\n---\n# democap\n")
        (cap / "README.md").write_text("# democap\n")
        (cap / "skills" / "democap" / "SKILL.md").write_text(
            SKILL_MD.format(name="democap").replace("body\n", "{{tool: docs-search/q}}\n"))
        r = run(["render", str(cap), "democap", "--out", str(self.out), "--harness", "hermes"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mcp__docs_search__q", self.rendered())

    def test_an_escaped_tool_slot_stays_literal_and_is_not_validated(self):
        cap = self.slot_cap("Write \\{{tool: ghost/x}} and {{tool: docs-search/y}}.\n")
        r = self.render(cap, "--harness", "hermes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Write {{tool: ghost/x}} and mcp__docs_search__y.", self.rendered())

    def test_an_escaped_tool_slot_alone_needs_no_harness(self):
        r = self.render(self.slot_cap("Write \\{{tool: a/b}}.\n"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("{{tool: a/b}}", self.rendered())

    def test_a_tool_slot_naming_an_undeclared_server_exits_18(self):
        r = self.render(self.slot_cap("{{tool: ghost/x}}\n"), "--harness", "hermes")
        self.assertEqual(r.returncode, 18, r.stderr)
        self.assertIn("ghost", r.stderr)
        self.assertFalse((self.out / "democap").exists())

    def test_a_referenced_server_is_a_declared_server(self):
        self.cap("provcap", mcps="  search:\n    url: https://p\n")
        cap = self.slot_cap("{{tool: search/q}}\n", cap_id="mine",
                            mcps="  search: provcap/search\n")
        r = self.render(cap, "--harness", "hermes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mcp__search__q", self.rendered("mine"))

    def test_a_tool_slot_with_no_harness_known_exits_20(self):
        cap = self.slot_cap()
        r = self.render(cap)
        self.assertEqual(r.returncode, 20, r.stderr)
        self.assertIn("harness", r.stderr)
        self.assertFalse((self.out / "democap").exists())
        self.assertEqual(self.render(cap, home=False).returncode, 20)

    def test_a_sheet_without_tool_name_exits_18_naming_the_sheet(self):
        r = self.render(self.slot_cap(), "--harness", "codex")
        self.assertEqual(r.returncode, 18, r.stderr)
        self.assertIn("harness-codex.md", r.stderr)
        self.assertFalse((self.out / "democap").exists())

    def test_an_unknown_harness_has_no_sheet_and_exits_20(self):
        r = self.render(self.slot_cap(), "--harness", "ghost")
        self.assertEqual(r.returncode, 20, r.stderr)

    def test_an_agent_render_resolves_the_tool_slot(self):
        cap = self.cap()
        write_agent(cap, "archiver", front="model_class: balanced\nmcps:\n"
                    "  docs-search:\n    url: https://x\n",
                    body="Use {{{{tool: docs-search/find}}}}.\n")
        r = run(["--home", str(self.home), "render", str(cap), "--agent", "archiver",
                 "--out", str(self.out), "--harness", "nanobot"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Use mcp_docs-search_find.",
                      (self.out / "archiver" / "AGENTS.md").read_text())

    def test_a_render_with_no_tool_slot_needs_no_harness(self):
        cap = self.slot_cap("plain\n")
        r = self.render(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("plain", self.rendered())
        r = self.render(cap, "--harness", "ghost", "--force")
        self.assertEqual(r.returncode, 0, r.stderr)


class UsesTest(unittest.TestCase):
    """`uses` (RFC-009 option 2) — a consumer's agent loading a skill another capability
    ships. Mirrors `aos_cap.manifest` (validation, `uses_rows`) and the `uses_links` half of
    `commands/lockfile.py`. The incident behind it: a provider's upgrade re-derived its links
    from its own `used_by` and moved the consumer's link away, silently, for two weeks."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / ".aos").mkdir(parents=True)
        run(["--home", str(self.home), "init"])
        self.prov = write_cap(self.home, "provcap", ["provcap", "share"], prefix="prov-")

    def tearDown(self):
        self.tmp.cleanup()

    def consumer(self, refs=("provcap/share",), depends=(), agents=("scribe",)):
        cap = write_cap(self.home, "conscap", ["conscap"], root="personal", depends=depends)
        for a in agents:
            write_agent(cap, a, front=f"skills: [{', '.join(refs)}]\n")
        return cap

    def manifest(self, cap):
        return run(["--home", str(self.home), "manifest", str(cap)])

    def cap_cmd(self, *args):
        return run(["--home", str(self.home), *args])

    def link(self, name, target):
        link = self.home / "harness" / name / target.name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        return link

    # -- manifest ----------------------------------------------------------
    def test_valid_grant_carries_the_providers_installed_name(self):
        # Consumer in personal/, provider in upstream/ — the normal household shape.
        r = self.manifest(self.consumer())
        self.assertEqual(r.returncode, 0, r.stderr)
        row = json.loads(r.stdout)["uses"][0]
        self.assertEqual(row["installed_name"], "prov-share")   # the PROVIDER's prefix
        self.assertEqual(row["agents"], ["scribe"])

    def test_requires_unions_depends_and_referenced_capabilities(self):
        """A referenced capability need not be listed in depends; `requires` is the union."""
        write_cap(self.home, "othercap", ["othercap"])
        data = json.loads(self.manifest(self.consumer(depends=("othercap",))).stdout)
        self.assertEqual(data["requires"], ["othercap", "provcap"])
        shutil.rmtree(self.home / "personal")
        data = json.loads(self.manifest(self.consumer()).stdout)
        self.assertEqual(data["requires"], ["provcap"])

    def test_a_capability_cannot_reference_itself_with_two_segments(self):
        r = self.manifest(self.consumer(("conscap/conscap",)))
        self.assertEqual(r.returncode, 12)
        self.assertIn("use 'conscap'", r.stderr)

    def test_skill_must_be_a_root_skill_of_the_provider(self):
        r = self.manifest(self.consumer(("provcap/nosuch",)))
        self.assertEqual(r.returncode, 12)
        self.assertIn("ships no root skill 'nosuch'", r.stderr)
        shutil.rmtree(self.home / "personal")
        write_private_skill(self.prov, "keeper", "hidden")
        write_agent(self.prov, "keeper")
        r = self.manifest(self.consumer(("provcap/hidden",)))
        self.assertEqual(r.returncode, 12)
        self.assertIn("ships no root skill 'hidden'", r.stderr)

    def test_unknown_provider_is_exit_12(self):
        r = self.manifest(self.consumer(("ghostcap/share",)))
        self.assertEqual(r.returncode, 12)
        self.assertIn("capability 'ghostcap'", r.stderr)

    # -- preferred ---------------------------------------------------------
    def prefers(self, name="provcap", extra=""):
        cap = self.consumer()
        write_agent(cap, "scribe", front="skills: [provcap/share]\nmcps: {desk: provcap/desk}\n")
        cm, pm = cap / "CAPABILITY.md", self.prov / "CAPABILITY.md"
        cm.write_text(cm.read_text().replace("tags:", f"depends: {{preferred: [{name}]{extra}}}\ntags:", 1))
        if "mcps:" not in pm.read_text():
            pm.write_text(pm.read_text().replace("tags:", "mcps: {desk: {command: npx}}\ntags:", 1))
        return cap

    def rows(self, cap):
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads(r.stdout)
        return m["preferred"][0]["installed"], len(m["uses"]), len(m["mcps"]), m["requires"]

    def test_a_preferred_capability_counts_only_while_it_is_installed(self):
        cap = self.prefers()
        self.assertEqual(self.rows(cap), (False, 0, 0, []))     # a source alone is not an install
        self.assertEqual(self.cap_cmd("record", "provcap", "--version", "1.0.0").returncode, 0)
        self.assertEqual(self.rows(cap), (True, 1, 1, []))
        self.assertEqual(self.cap_cmd("remove", "provcap").returncode, 0)
        self.assertEqual(self.rows(cap), (False, 0, 0, []))

    def test_a_preferred_capability_may_have_no_source_and_is_never_downloaded(self):
        cap = self.prefers("alice/caps/provcap")
        shutil.rmtree(self.prov)
        self.assertEqual(self.rows(cap), (False, 0, 0, []))
        r = self.cap_cmd("vendor", "stage", str(cap))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nothing to stage", r.stdout)

    def test_the_same_name_from_another_repo_is_not_the_preferred_one(self):
        cap = self.prefers("alice/caps/provcap")
        self.cap_cmd("record", "provcap", "--version", "1.0.0")
        self.assertEqual(self.rows(cap), (False, 0, 0, []))

    def test_a_bad_line_still_fails_once_the_preferred_one_is_installed(self):
        cap = self.prefers()
        write_agent(cap, "scribe", front="skills: [provcap/nosuch]\n")
        self.cap_cmd("record", "provcap", "--version", "1.0.0")
        r = self.manifest(cap)
        self.assertEqual(r.returncode, 12)
        self.assertIn("ships no root skill 'nosuch'", r.stderr)

    def test_required_and_preferred_at_once_is_refused(self):
        r = self.manifest(self.prefers(extra=", capabilities: [provcap]"))
        self.assertEqual(r.returncode, 12)
        self.assertIn("already in depends", r.stderr)

    # -- lockfile ----------------------------------------------------------
    def test_uses_link_roundtrip_and_damage_is_drift(self):
        target = self.prov / "skills" / "share"
        link = self.link("scribe", target)
        r = self.cap_cmd("record", "conscap", "--version", "1.0.0", "--uses-link", f"main={link}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 uses links", r.stdout)
        entry = json.loads(self.cap_cmd("show", "conscap").stdout)
        self.assertEqual(entry["uses_links"],
                         {str(link): {"target": str(target), "agent": "main"}})
        self.assertEqual(entry["links"], {})
        self.assertEqual(self.cap_cmd("verify", "conscap").returncode, 0)
        link.unlink()
        v = self.cap_cmd("verify", "conscap")
        self.assertEqual(v.returncode, 13)
        self.assertIn("MISSING LINK", v.stdout)

    def test_a_link_has_exactly_one_owner(self):
        """PIN: the 9/22 shape. The consumer's link sat on the provider's entry, so the
        provider's re-record decided where it lived. With one owner per link, recording a
        path another entry holds is refused (19) and the lockfile is left untouched."""
        link = self.link("scribe", self.prov / "skills" / "share")
        r = self.cap_cmd("record", "conscap", "--version", "1.0.0", "--uses-link", f"main={link}")
        self.assertEqual(r.returncode, 0, r.stderr)
        lock = self.home / ".aos" / "installs.lock.yaml"
        before = lock.read_text()
        r = self.cap_cmd("record", "provcap", "--version", "1.0.0", "--link", f"main={link}")
        self.assertEqual(r.returncode, 19)
        self.assertIn("LINK_OWNED", r.stderr)
        self.assertIn("'conscap'", r.stderr)
        self.assertEqual(lock.read_text(), before)
        # and the other direction: a provider's own link is never claimable as a used one
        own = self.link("main", self.prov / "skills" / "provcap")
        self.assertEqual(self.cap_cmd("record", "provcap", "--version", "1.0.0",
                                      "--link", f"main={own}").returncode, 0)
        r = self.cap_cmd("record", "conscap", "--version", "1.0.0", "--uses-link", f"main={own}")
        self.assertEqual(r.returncode, 19)

    def test_rerecording_your_own_links_is_not_a_conflict(self):
        link = self.link("scribe", self.prov / "skills" / "share")
        for _ in range(2):
            r = self.cap_cmd("record", "conscap", "--version", "1.0.0", "--uses-link", f"main={link}")
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_one_path_cannot_be_both_kinds(self):
        link = self.link("scribe", self.prov / "skills" / "share")
        r = self.cap_cmd("record", "conscap", "--version", "1.0.0",
                         "--link", f"main={link}", "--uses-link", f"main={link}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("both --link and --uses-link", r.stderr)

    def test_a_consumers_uses_link_is_not_a_name_claim(self):
        """PIN: `links` basenames are name claims. Had the consumer recorded the provider's
        skill there, the provider's own upgrade gate would report its own skill as taken."""
        link = self.link("scribe", self.prov / "skills" / "share")
        link = link.rename(link.parent / "prov-share")
        self.assertEqual(self.cap_cmd("record", "conscap", "--version", "1.0.0",
                                      "--uses-link", f"main={link}").returncode, 0)
        r = self.cap_cmd("skills", str(self.prov), "--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # -- remove ------------------------------------------------------------
    def consumer_link_into_provider_render(self):
        target = self.home / "rendered" / "provcap" / "skills" / "share"
        target.mkdir(parents=True)
        link = self.link("scribe", target)
        r = self.cap_cmd("record", "conscap", "--version", "1.0.0", "--uses-link", f"main={link}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cap_cmd("record", "provcap", "--version", "1.0.0").returncode, 0)
        return link, target

    def test_remove_is_refused_while_another_entry_links_into_the_render(self):
        link, target = self.consumer_link_into_provider_render()
        shutil.rmtree(self.home / "rendered" / "provcap")      # the render may already be gone
        r = self.cap_cmd("remove", "provcap")
        self.assertEqual(r.returncode, 27)
        self.assertIn(f"STILL_LINKED: {link} (recorded by 'conscap') -> {target}", r.stderr)
        self.assertIn("'conscap'", r.stderr.splitlines()[-1])
        self.assertEqual(self.cap_cmd("show", "provcap").returncode, 0)

    def test_remove_proceeds_once_the_other_entry_drops_the_link(self):
        self.consumer_link_into_provider_render()
        self.assertEqual(self.cap_cmd("remove", "provcap").returncode, 27)
        self.assertEqual(self.cap_cmd("record", "conscap", "--version", "1.0.0").returncode, 0)
        r = self.cap_cmd("remove", "provcap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cap_cmd("show", "provcap").returncode, 14)

    def test_an_entrys_own_links_into_its_render_do_not_block_its_removal(self):
        own = self.home / "rendered" / "provcap" / "skills" / "provcap"
        own.mkdir(parents=True)
        link = self.link("main", own)
        self.assertEqual(self.cap_cmd("record", "provcap", "--version", "1.0.0",
                                      "--link", f"main={link}").returncode, 0)
        r = self.cap_cmd("remove", "provcap")
        self.assertEqual(r.returncode, 0, r.stderr)


def tree_bytes(root):
    """Every file and symlink under `root` as {relative path: bytes or link target} — the
    "wrote nothing" assertion compares two of these."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        rel = os.fspath(p.relative_to(root))
        if p.is_symlink():
            out[rel] = "-> " + os.readlink(p)
        elif p.is_file():
            out[rel] = p.read_bytes()
    return out


def trashed_names():
    files = TRASH_HOME / "Trash" / "files"
    return sorted(p.name for p in files.iterdir()) if files.is_dir() else []


def empty_trash():
    shutil.rmtree(TRASH_HOME / "Trash", ignore_errors=True)


class RenderedTest(unittest.TestCase):
    """`swap` / `discard` and the guards that keep a render's writes in
    `rendered/.staging/<id>/` — `render --out`, `record`, `rehash` (capability-lifecycle 0.7.0)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        (self.home / ".aos").mkdir(parents=True)
        run(["--home", str(self.home), "init"])
        empty_trash()
        self.rendered = self.home / "rendered"
        self.links = root / "harness" / "skills"
        self.links.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(["--home", str(self.home), *args])

    def stage(self, cap, body="new\n", rel="skills/democap/SKILL.md"):
        f = self.rendered / ".staging" / cap / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
        return f

    def live(self, cap, body="old\n", rel="skills/democap/SKILL.md"):
        f = self.rendered / cap / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
        return f

    # -- swap -----------------------------------------------------------------
    def test_swap_replaces_the_live_render_and_trashes_the_old_one(self):
        live = self.live("democap")
        (self.links / "democap").symlink_to(live.parent)
        self.stage("democap")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(live.read_text(), "new\n")
        self.assertEqual((self.links / "democap" / "SKILL.md").read_text(), "new\n")
        self.assertFalse((self.rendered / ".staging" / "democap").exists())
        self.assertFalse((self.rendered / ".replaced" / "democap").exists())
        self.assertEqual(trashed_names(), ["democap"])

    def test_swap_on_a_first_install_only_moves_the_staged_render_in(self):
        self.stage("democap")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first install", r.stdout)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "new\n")
        self.assertEqual(trashed_names(), [])

    def test_swap_puts_an_interrupted_swaps_old_render_back_live(self):
        # PIN: a crash between swap's two renames leaves the only copy of the old render in
        # .replaced/<id> and no live render; the next swap must not trash it.
        aside = self.rendered / ".replaced" / "democap" / "skills/democap/SKILL.md"
        aside.parent.mkdir(parents=True)
        aside.write_text("old\n")
        self.stage("democap")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 26)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "old\n")
        self.assertTrue((self.rendered / ".staging" / "democap").is_dir())
        self.assertEqual(self.cli("swap", "democap").returncode, 0)

    def test_swap_trashes_a_finished_swaps_leftover_and_proceeds(self):
        self.live("democap")
        aside = self.rendered / ".replaced" / "democap" / "x"
        aside.parent.mkdir(parents=True)
        aside.write_text("stale\n")
        self.stage("democap")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "new\n")
        self.assertEqual(len(trashed_names()), 2, "the leftover and the replaced render")

    @unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
    def test_swap_puts_the_old_render_back_when_the_second_rename_fails(self):
        # The live render is moved aside, then moving the staged one in fails (its parent is
        # read-only, so it cannot leave): the old render must be live again, untrashed.
        self.live("democap")
        self.stage("democap")
        staging = self.rendered / ".staging"
        staging.chmod(0o555)
        try:
            r = self.cli("swap", "democap")
        finally:
            staging.chmod(0o755)
        self.assertEqual(r.returncode, 1)
        self.assertIn("back in place", r.stderr)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "old\n")
        self.assertFalse((self.rendered / ".replaced" / "democap").exists())
        self.assertEqual(trashed_names(), [])

    def test_swap_refuses_staged_bytecode(self):
        self.live("democap")
        self.stage("democap", rel="adapters/gate/__pycache__/x.cpython-312.pyc", body="x")
        self.assertEqual(self.cli("swap", "democap").returncode, 23)

    def test_render_leaves_bytecode_behind_and_creates_rendered_owner_only(self):
        cap = write_cap(self.home, "democap", ["democap"])
        (cap / "skills" / "democap" / "__pycache__").mkdir()
        (cap / "skills" / "democap" / "__pycache__" / "x.pyc").write_bytes(b"\x00")
        r = self.cli("render", str(cap), "democap", "--out",
                     str(self.rendered / ".staging" / "democap" / "skills"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(list((self.rendered / ".staging").rglob("*.pyc")))
        self.assertEqual(self.rendered.stat().st_mode & 0o777, 0o700)

    def test_swap_refuses_a_staged_file_naming_its_own_staging_path(self):
        self.live("democap")
        staged = self.rendered / ".staging" / "democap"
        self.stage("democap", body=f"run {staged}/skills/democap/run.sh\n")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 23)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "old\n")

    def test_swap_refuses_a_staged_tree_that_drops_a_linked_target(self):
        # PIN: a staged render without adapters/ would leave a gate plugin's link dangling.
        plugin = self.live("democap", rel="adapters/plugins/gate/__init__.py")
        link = self.links.parent / "plugins" / "gate"
        link.parent.mkdir()
        link.symlink_to(plugin.parent)
        self.assertEqual(self.cli("record", "democap", "--version", "1.0.0",
                                  "--link", f"main={link}").returncode, 0)
        self.stage("democap")
        r = self.cli("swap", "democap")
        self.assertEqual(r.returncode, 23)
        self.assertIn("dangling", r.stderr)
        self.assertTrue(link.exists())

    # -- discard ----------------------------------------------------------------
    def test_discard_trashes_the_staged_render_and_leaves_the_live_one(self):
        live = self.live("democap")
        before = tree_bytes(self.rendered / "democap")
        self.stage("democap")
        r = self.cli("discard", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.rendered / ".staging" / "democap").exists())
        self.assertEqual(tree_bytes(self.rendered / "democap"), before)
        self.assertEqual(live.read_text(), "old\n")
        self.assertEqual(trashed_names(), ["democap"])

    def test_swap_and_discard_refuse_anything_but_a_capability_id(self):
        # PIN: `discard ..` resolves .staging/.. to rendered/ itself, inside the tree.
        self.live("democap")
        self.stage("democap")
        before = tree_bytes(self.rendered)
        for verb in ("swap", "discard"):
            for bad in ("..", ".staging", "", "a/b", "Democap"):
                r = self.cli(verb, bad)
                self.assertEqual(r.returncode, 21, f"{verb} {bad!r}: {r.stderr}")
        self.assertEqual(tree_bytes(self.rendered), before)

    def test_swap_and_discard_refuse_a_symlinked_staging_dir(self):
        live = self.live("democap")
        (self.rendered / ".staging").mkdir()
        (self.rendered / ".staging" / "democap").symlink_to(self.rendered / "democap")
        for verb in ("swap", "discard"):
            self.assertEqual(self.cli(verb, "democap").returncode, 21)
        self.assertEqual(live.read_text(), "old\n")

    def test_swap_without_a_staged_render_exits_22(self):
        self.assertEqual(self.cli("swap", "democap").returncode, 22)
        self.assertEqual(self.cli("discard", "democap").returncode, 22)

    # -- render writes only to staging -------------------------------------------
    def test_render_into_staging_is_accepted(self):
        cap = write_cap(self.home, "democap", ["democap"])
        r = self.cli("render", str(cap), "democap", "--out",
                     str(self.rendered / ".staging" / "democap" / "skills"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.rendered / ".staging/democap/skills/democap/SKILL.md").is_file())

    def test_render_out_at_the_staging_root_is_refused_and_writes_nothing(self):
        cap = write_cap(self.home, "democap", ["democap"])
        before = tree_bytes(self.home)
        r = self.cli("render", str(cap), "democap", "--out", str(self.rendered / ".staging"))
        self.assertEqual(r.returncode, 24, r.stderr)
        self.assertIn(".staging/democap/", r.stderr)
        self.assertEqual(tree_bytes(self.home), before)
        self.assertFalse((self.rendered / ".staging").exists())

    def test_render_into_another_capabilitys_staging_dir_is_refused(self):
        cap = write_cap(self.home, "democap", ["democap"])
        r = self.cli("render", str(cap), "democap", "--out",
                     str(self.rendered / ".staging" / "othercap" / "skills"))
        self.assertEqual(r.returncode, 24, r.stderr)
        self.assertFalse((self.rendered / ".staging" / "othercap").exists())

    def test_render_into_the_live_render_is_refused_and_writes_nothing(self):
        # PIN: `render --force` is rmtree-then-copy; into rendered/<id> it would replace a
        # live render with no gate and no trash.
        cap = write_cap(self.home, "democap", ["democap"])
        self.live("democap")
        before = tree_bytes(self.rendered)
        for out in (self.rendered / "democap" / "skills",
                    self.rendered / ".staging" / ".." / "democap" / "skills"):
            r = self.cli("render", str(cap), "democap", "--out", str(out), "--force")
            self.assertEqual(r.returncode, 24, f"{out}: {r.stderr}")
        self.assertEqual(tree_bytes(self.rendered), before)

    def test_render_through_a_symlinked_staging_dir_is_refused(self):
        cap = write_cap(self.home, "democap", ["democap"])
        self.live("democap")
        (self.rendered / ".staging").mkdir()
        (self.rendered / ".staging" / "democap").symlink_to(self.rendered / "democap")
        r = self.cli("render", str(cap), "democap", "--force", "--out",
                     str(self.rendered / ".staging" / "democap" / "skills"))
        self.assertEqual(r.returncode, 24)
        self.assertEqual((self.rendered / "democap/skills/democap/SKILL.md").read_text(), "old\n")

    def test_render_under_personal_is_refused(self):
        cap = write_cap(self.home, "democap", ["democap"])
        out = self.home / "personal" / "capabilities" / "democap" / "skills"
        r = self.cli("render", str(cap), "democap", "--out", str(out))
        self.assertEqual(r.returncode, 24)
        self.assertFalse(out.exists())

    def test_record_and_rehash_refuse_a_staged_path(self):
        staged = self.stage("democap")
        r = self.cli("record", "democap", "--version", "1.0.0", "--artifact", str(staged))
        self.assertEqual(r.returncode, 24)
        link = self.links / "democap"
        link.symlink_to(staged.parent)
        r = self.cli("record", "democap", "--version", "1.0.0", "--link", f"main={link}")
        self.assertEqual(r.returncode, 24)
        self.assertNotIn("democap", yaml.safe_load(
            (self.home / ".aos" / "installs.lock.yaml").read_text())["installs"])
        lock = self.home / ".aos" / "installs.lock.yaml"
        lock.write_text(yaml.safe_dump({"version": 1, "installs": {"democap": {
            "version": "1.0.0", "artifacts": {str(staged): "0" * 64}}}}))
        self.assertEqual(self.cli("rehash", "democap").returncode, 24)


class AdaptTest(unittest.TestCase):
    """What the tool fills from MOD.md, and the rule that everything it does not mark for
    adaptation goes live exactly as rendered. Mirrors `aos_cap.values`, `aos_cap.mechanical`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve() / "home"
        (self.home / ".aos").mkdir(parents=True)
        run(["--home", str(self.home), "init"])
        empty_trash()
        self.staged = self.home / "rendered" / ".staging" / "democap"
        self.live = self.home / "rendered" / "democap"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(["--home", str(self.home), *args])

    def cap(self, body="body\n", adapt=False, cap_id="democap"):
        cap = write_cap(self.home, cap_id, [cap_id, "sort"], agents=["helper"])
        front = "metadata:\n  aos:\n    adapt: true\n" if adapt else ""
        (cap / "skills" / "sort" / "SKILL.md").write_text(
            f"---\nname: sort\ndescription: d. Use when d.\n{front}---\n{body}")
        (cap / "skills" / "sort" / "run.py").write_text("print(1)\n")
        return cap

    def mod(self, text, cap_id="democap"):
        p = self.home / "personal" / "capabilities" / cap_id / "MOD.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def render(self, cap, unit="sort", *extra):
        what, sub = ([unit], "skills") if unit != "helper" else (["--agent", unit], "agents")
        return self.cli("render", str(cap), *what, "--out",
                        str(self.home / "rendered/.staging" / cap.name / sub), *extra)

    def sort_md(self, root=None):
        return (root or self.staged) / "skills" / "democap-sort" / "SKILL.md"

    # -- values ---------------------------------------------------------------
    def test_answers_and_the_home_path_are_filled(self):
        self.mod("---\nanswers:\n  hour: '22:00'\n  days: [Sun, Mon]\n  loud: true\n---\n")
        r = self.render(self.cap("{{mod: hour}} {{mod: days}} {{mod: loud}} <aos_home>/x\n"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"22:00 Sun, Mon true {self.home}/x", self.sort_md().read_text())
        self.assertNotIn("adapt", r.stdout)

    def test_an_agent_file_is_filled_too(self):
        cap = self.cap()
        write_agent(cap, "helper", body="At {{mod: hour}}.\n".replace("{", "{{").replace("}", "}}"))
        self.mod("---\nanswers:\n  hour: 9\n---\n")
        r = self.render(cap, "helper")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("At 9.", (self.staged / "agents/helper/AGENTS.md").read_text())

    def test_a_backslash_keeps_a_value_slot_literal(self):
        self.mod("---\nanswers:\n  hour: 9\n---\n")
        self.render(self.cap("write \\{{mod: hour}} and \\<aos_home>\n"))
        self.assertIn("write {{mod: hour}} and <aos_home>", self.sort_md().read_text())

    def test_an_unanswered_or_secret_key_stays_and_is_named(self):
        self.mod("---\nanswers:\n  tok: {store: env, key: T}\n---\n")
        r = self.render(self.cap("{{mod: tok}} {{mod: nope}}\n"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("unfilled: nope, tok", r.stdout)
        self.assertIn("{{mod: tok}} {{mod: nope}}", self.sort_md().read_text())

    def test_nothing_is_filled_under_templates(self):
        self.mod("---\nanswers:\n  hour: 9\n---\n")
        cap = self.cap()
        (cap / "skills/sort/templates").mkdir()
        (cap / "skills/sort/templates/t.md").write_text("{{mod: hour}} <aos_home>\n")
        self.render(cap)
        self.assertEqual((self.sort_md().parent / "templates/t.md").read_text(),
                         "{{mod: hour}} <aos_home>\n")

    def test_capability_lifecycle_reads_the_root_mod(self):
        (self.home / "personal").mkdir()
        (self.home / "personal/MOD.md").write_text("---\nanswers:\n  hour: 9\n---\n")
        cap = self.cap("{{mod: hour}}\n", cap_id="capability-lifecycle")
        r = self.render(cap)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("\n9\n", (self.home / "rendered/.staging/capability-lifecycle/skills/"
                                "capability-lifecycle-sort/SKILL.md").read_text())

    # -- who is adapted -------------------------------------------------------
    def test_a_marked_skill_says_adapt(self):
        self.assertIn("adapt:", self.render(self.cap(adapt=True)).stdout)

    def test_mod_may_mark_a_skill_or_an_agent(self):
        self.mod("---\nadapt: [sort, agents/helper]\n---\nBe brief.\n")
        cap = self.cap()
        self.assertIn("adapt:", self.render(cap).stdout)
        self.assertIn("adapt:", self.render(cap, "helper").stdout)

    def test_mod_marking_an_unknown_unit_is_rejected(self):
        self.mod("---\nadapt: [ghost]\n---\n")
        r = self.render(self.cap())
        self.assertEqual(r.returncode, 12)
        self.assertIn("ghost", r.stderr)

    # -- swap's guard ----------------------------------------------------------
    def swap(self):
        return self.cli("swap", "democap")

    def test_swap_accepts_an_untouched_render(self):
        self.render(self.cap())
        r = self.swap()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_swap_refuses_an_edit_to_an_unmarked_skill(self):
        self.render(self.cap())
        self.sort_md().write_text(self.sort_md().read_text() + "more\n")
        r = self.swap()
        self.assertEqual(r.returncode, 28)
        self.assertIn("skills/democap-sort/SKILL.md", r.stderr)
        self.assertFalse(self.live.exists())

    def test_swap_accepts_a_body_edit_in_an_adapted_skill(self):
        self.render(self.cap(adapt=True))
        self.sort_md().write_text(self.sort_md().read_text() + "more\n")
        r = self.swap()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("more", self.sort_md(self.live).read_text())

    def test_swap_refuses_frontmatter_script_and_file_changes_in_an_adapted_skill(self):
        for change in ("front", "script", "extra", "gone"):
            with self.subTest(change=change):
                shutil.rmtree(self.home / "upstream", ignore_errors=True)
                self.render(self.cap(adapt=True), "sort", "--force")
                d = self.sort_md().parent
                if change == "front":
                    self.sort_md().write_text(self.sort_md().read_text().replace("d. Use", "x. Use"))
                elif change == "script":
                    (d / "run.py").write_text("print(2)\n")
                elif change == "extra":
                    (d / "extra.md").write_text("x\n")
                else:
                    (d / "run.py").unlink()
                self.assertEqual(self.swap().returncode, 28)

    def test_swap_refuses_a_unit_the_package_does_not_ship(self):
        self.render(self.cap())
        (self.staged / "skills/stranger").mkdir()
        (self.staged / "skills/stranger/SKILL.md").write_text("x\n")
        r = self.swap()
        self.assertEqual(r.returncode, 28)
        self.assertIn("skills/stranger", r.stderr)

    # -- reuse -----------------------------------------------------------------
    def installed(self, body="body\n"):
        cap = self.cap(body, adapt=True)
        self.render(cap)
        self.sort_md().write_text(self.sort_md().read_text() + "woven\n")
        self.assertEqual(self.swap().returncode, 0)
        self.record()
        return cap

    def record(self):
        files = [a for f in sorted(self.live.rglob("*")) if f.is_file()
                 for a in ("--artifact", str(f))]
        r = self.cli("record", "democap", "--version", "1.0.0", *files)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_an_unchanged_input_keeps_the_live_text_under_the_new_version(self):
        cap = self.installed()
        mf = cap / "CAPABILITY.md"
        mf.write_text(mf.read_text().replace("1.0.0", "1.1.0"))
        r = self.render(cap)
        self.assertIn("unchanged input", r.stdout)
        text = self.sort_md().read_text()
        self.assertIn("woven", text)
        self.assertIn("democap@1.1.0", text)
        self.assertEqual(self.swap().returncode, 0)

    def test_changed_source_mod_or_live_text_is_adapted_again(self):
        for change in ("source", "mod", "live"):
            with self.subTest(change=change):
                shutil.rmtree(self.home / "upstream", ignore_errors=True)
                shutil.rmtree(self.home / "personal", ignore_errors=True)
                shutil.rmtree(self.home / "rendered", ignore_errors=True)
                cap = self.installed()
                if change == "source":
                    (cap / "skills/sort/run.py").write_text("print(3)\n")
                elif change == "mod":
                    self.mod("---\nanswers: {}\n---\nBe brief.\n")
                else:
                    p = self.sort_md(self.live)
                    p.write_text(p.read_text() + "hand edit\n")
                r = self.render(cap)
                self.assertIn("adapt: weave", r.stdout)
                self.assertNotIn("woven", self.sort_md().read_text())

    def test_rehash_never_pairs_newer_source_with_the_live_text(self):
        cap = self.installed()
        mf = cap / "CAPABILITY.md"
        mf.write_text(mf.read_text().replace("1.0.0", "1.1.0"))
        (cap / "skills/sort/SKILL.md").write_text((cap / "skills/sort/SKILL.md").read_text() + "new upstream line\n")
        self.assertEqual(self.cli("rehash", "democap").returncode, 0)
        self.assertIn("adapt: weave", self.render(cap).stdout)
        self.assertIn("new upstream line", self.sort_md().read_text())

    def test_rehash_after_an_evolve_records_the_new_input(self):
        cap = self.installed()
        self.mod("---\nanswers: {}\n---\nBe brief.\n")
        p = self.sort_md(self.live)
        p.write_text(p.read_text() + "brief\n")
        self.assertEqual(self.cli("rehash", "democap").returncode, 0)
        r = self.render(cap)
        self.assertIn("unchanged input", r.stdout)
        self.assertIn("brief", self.sort_md().read_text())


class ToolIdentityTest(unittest.TestCase):
    """The command name and the version pair. Both drifted silently once: the rename left
    `pyproject.toml` at 0.3.4 while CAPABILITY.md said 0.3.5, and nothing failed — there was
    no --version verb and no gate on the pair. Mirrors test_kb.py's equivalent."""

    def declared(self):
        return re.search(r"^version: (\S+)",
                         (REPO / "capabilities/capability-lifecycle/CAPABILITY.md").read_text(),
                         re.M).group(1)

    def test_the_command_is_aos_cap(self):
        r = run(["--version"])
        self.assertEqual(r.returncode, 0, r.stderr)
        # Read from the manifest, not pinned: the number is the capability's, and a literal
        # here is one more thing a bump has to remember.
        self.assertIn(f"aos-cap {self.declared()}", r.stdout)

    def test_pyproject_version_tracks_the_capability(self):
        """PIN: the comment in pyproject says it tracks the capability version. Nothing
        enforced that, so it silently fell a patch behind during the rename."""
        declared = self.declared()
        pyproject = (TOOL_DIR / "pyproject.toml").read_text()
        # re.M, because assertRegex does not apply it and `^` would only match the
        # string start — which is `[project]`, not the version line.
        self.assertTrue(re.search(rf'^version = "{re.escape(declared)}"', pyproject, re.M),
                        f"pyproject version does not track the capability's {declared}")

    def test_the_old_command_name_is_gone(self):
        pyproject = (TOOL_DIR / "pyproject.toml").read_text()
        self.assertIn('name = "aos-cap"', pyproject)
        self.assertIn('aos-cap = "aos_cap.cli:main"', pyproject)
        # Spelled defensively: a sed sweep of the module name would rewrite a naive check
        # into passing against itself.
        old_pkg, old_mod = "aos" + "-lock", "aos" + "_lock"
        self.assertNotIn(old_pkg, pyproject)
        self.assertNotIn(old_mod, pyproject)
        self.assertFalse((TOOL_DIR / "src" / old_mod).exists())


class InstalledScriptTest(unittest.TestCase):
    """The one thing CliRunner structurally cannot prove: that `[project.scripts]
    aos-cap = "aos_cap.cli:main"` actually resolves and runs as an installed console
    script, crossing a real process boundary. Every other class in this file runs
    in-process — this is deliberately the sole subprocess survivor."""

    def run_installed(self, args, env_extra=None):
        # The same throwaway HOME as `run()`; uv keeps its real cache and interpreters,
        # which otherwise default to paths under HOME and would re-download per call.
        env = dict(os.environ)
        env.pop("AOS_HOME", None)
        env.update({"UV_CACHE_DIR": self.uv_dir("cache"),
                    "UV_PYTHON_INSTALL_DIR": self.uv_dir("python")})
        with tempfile.TemporaryDirectory() as home:
            env.update({"HOME": home, **(env_extra or {})})
            return subprocess.run(["uv", "run", "--quiet", "--project", str(TOOL_DIR),
                                   "aos-cap", *args],
                                  capture_output=True, text=True, env=env)

    @staticmethod
    def uv_dir(kind):
        return subprocess.run(["uv", kind, "dir"], capture_output=True,
                              text=True).stdout.strip()

    def test_the_installed_script_runs_and_reports_its_version(self):
        r = self.run_installed(["--version"])
        self.assertEqual(r.returncode, 0, r.stderr)
        declared = re.search(r"^version: (\S+)",
                             (REPO / "capabilities/capability-lifecycle/CAPABILITY.md").read_text(),
                             re.M).group(1)
        self.assertIn(f"aos-cap {declared}", r.stdout)

    def test_the_installed_script_completes_a_real_verb_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            (home / ".aos").mkdir(parents=True)
            artifact = home / "artifact.md"
            artifact.write_text("alpha\n")
            r = self.run_installed(["--home", str(home), "init"])
            self.assertEqual(r.returncode, 0, r.stderr)
            r = self.run_installed(["--home", str(home), "record", "democap",
                                    "--version", "1.2.3", "--artifact", str(artifact)])
            self.assertEqual(r.returncode, 0, r.stderr)
            r = self.run_installed(["--home", str(home), "list"])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("democap  1.2.3", r.stdout)


class SheetCommandTest(unittest.TestCase):
    """`adapt` (one harness call per marked unit, edits applied by the tool) and `link` (the
    placement table turned into symlinks). The harness is a script that prints a canned reply.
    Mirrors `aos_cap.adapt`, `aos_cap.commands.adapt`, `aos_cap.commands.link`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.home, self.user = self.root / "home", self.root / "user"
        (self.home / ".aos").mkdir(parents=True)
        (self.user / ".hh").mkdir(parents=True)
        self.cli("init")
        empty_trash()
        self.reply, self.asked = self.root / "reply", self.root / "asked"
        self.fake = self.root / "fakeharness"
        self.fake.write_text(f"#!/bin/sh\necho call >> {self.root}/calls\ncat > {self.asked}\n"
                             f"cat {self.reply}\n")
        self.fake.chmod(0o755)
        self.sheet(f"  one_shot:\n    primitive: a print-mode call\n    run: {self.fake} -p\n")
        self.cap = write_cap(self.home, "democap", ["democap", "sort"], agents=["helper"])
        (self.cap / "skills/sort/SKILL.md").write_text(
            "---\nname: sort\ndescription: d. Use when d.\n---\nSort by date.\nThen stop.\n")
        self.mod("Sort by size, not by date.\n")
        self.staged = self.home / "rendered/.staging/democap"
        self.live = self.home / "rendered/democap"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(["--home", str(self.home), *args], env_extra={"HOME": str(self.user)})

    def sheet(self, one_shot="", skill=None):
        skill = skill or "{main: ~/.hh/skills/<installed>, agent: ~/.hh/profiles/<agent>/skills/<installed>}"
        d = self.home / "upstream/capabilities/capability-lifecycle/skills/capability-lifecycle/reference"
        d.mkdir(parents=True, exist_ok=True)
        (d / "harness-fake.md").write_text(
            f"---\nharness: fake\nmapping:\n  skill:\n    primitive: a link\n    where: {skill}\n"
            f"{one_shot}---\n# Fake\n")
        (self.home / ".aos/harness.yml").write_text("harness: fake\nsheet: /nope\ncli: null\n")

    def mod(self, prose, adapt="[sort]"):
        p = self.home / "personal/capabilities/democap/MOD.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"---\nadapt: {adapt}\n---\n{prose}")

    def render(self):
        for s in ("democap", "sort"):
            r = self.cli("render", str(self.cap), s, "--out", str(self.staged / "skills"), "--force")
            self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("render", str(self.cap), "--agent", "helper", "--out",
                     str(self.staged / "agents"), "--force")
        self.assertEqual(r.returncode, 0, r.stderr)

    def answer(self, *edits):
        self.reply.write_text("Here you go:\n" + json.dumps({"edits": [
            {"file": f, "old": o, "new": n} for f, o, n in edits]}) + "\nDone.\n")

    def calls(self):
        p = self.root / "calls"
        return len(p.read_text().splitlines()) if p.exists() else 0

    def sort_md(self, root=None):
        return (root or self.staged) / "skills/democap-sort/SKILL.md"

    # -- adapt ----------------------------------------------------------------
    def test_adapt_applies_the_edits_and_swap_accepts_them(self):
        self.render()
        self.answer(("SKILL.md", "Sort by date.", "Sort by size."))
        r = self.cli("adapt", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("adapted democap:skills/democap-sort: 1 edit", r.stdout)
        self.assertIn("Sort by size.\nThen stop.", self.sort_md().read_text())
        self.assertEqual(self.cli("swap", "democap").returncode, 0)

    def test_adapt_prints_what_the_model_left_out(self):
        self.render()
        self.reply.write_text(json.dumps({"edits": [], "skipped": ["Sort by size: the text says so"]}))
        self.assertIn("skipped: Sort by size: the text says so", self.cli("adapt", "democap").stdout)

    def test_adapt_asks_with_the_statements_and_the_body_but_no_other_unit(self):
        self.render()
        self.answer()
        self.cli("adapt", "democap")
        asked = self.asked.read_text()
        self.assertIn("Sort by size, not by date.", asked)
        self.assertIn("Then stop.", asked)
        self.assertIn("sort -> democap-sort", asked)
        self.assertEqual(self.calls(), 1)

    def test_a_bad_edit_changes_nothing_and_exits_29_after_one_retry(self):
        self.render()
        before = self.sort_md().read_text()
        for edits in ([("SKILL.md", "Sort by date.", "Sort by size."), ("SKILL.md", "absent", "x")],
                      [("SKILL.md", "S", "x"), ("SKILL.md", "t", "x")],
                      [("../../democap/SKILL.md", "a", "x")],
                      [("SKILL.md", "name: democap-sort", "name: other")]):
            (self.root / "calls").unlink(missing_ok=True)
            self.answer(*edits)
            r = self.cli("adapt", "democap")
            self.assertEqual(r.returncode, 29, r.stdout + r.stderr)
            self.assertIn("skills/democap-sort", r.stderr)
            self.assertEqual(self.sort_md().read_text(), before)
            self.assertEqual(self.calls(), 2)

    def test_a_reply_without_edits_json_or_a_failing_harness_exits_29(self):
        self.render()
        self.reply.write_text("Sorry, no.\n")
        self.assertEqual(self.cli("adapt", "democap").returncode, 29)
        self.fake.write_text("#!/bin/sh\necho broke >&2\nexit 3\n")
        r = self.cli("adapt", "democap")
        self.assertEqual(r.returncode, 29)
        self.assertIn("broke", r.stderr)

    def test_adapt_leaves_an_adapted_or_reused_unit_alone(self):
        self.render()
        self.answer(("SKILL.md", "Sort by date.", "Sort by size."))
        self.cli("adapt", "democap")
        r = self.cli("adapt", "democap")
        self.assertEqual((r.returncode, self.calls()), (0, 1), r.stderr)
        self.assertIn("already adapted", r.stdout)
        self.cli("swap", "democap")
        self.cli("record", "democap", "--version", "1.0.0", "--artifact", str(self.sort_md(self.live)))
        self.render()
        self.cli("adapt", "democap")
        self.assertEqual(self.calls(), 1)

    def test_adapt_without_statements_asks_nothing(self):
        self.mod("\n")
        self.render()
        r = self.cli("adapt", "democap")
        self.assertEqual((r.returncode, self.calls()), (0, 0), r.stderr)

    def test_adapt_needs_a_staged_render_and_a_harness_with_a_one_shot_call(self):
        self.assertEqual(self.cli("adapt", "democap").returncode, 22)
        self.render()
        self.sheet("  one_shot:\n    support: none\n    instead: weave by hand\n")
        r = self.cli("adapt", "democap")
        self.assertEqual(r.returncode, 29)
        self.assertIn("by hand", r.stderr)

    # -- link -----------------------------------------------------------------
    def go_live(self):
        self.render()
        self.assertEqual(self.cli("swap", "democap").returncode, 0)
        (self.user / ".hh/profiles/democap-helper").mkdir(parents=True, exist_ok=True)

    def at(self, name, agent=None):
        return self.user / ".hh" / (f"profiles/{agent}/skills" if agent else "skills") / name

    def test_link_creates_every_placement_and_prints_the_record_flags(self):
        write_private_skill(self.cap, "helper", "tidy")
        self.render()
        self.cli("render", str(self.cap), "tidy", "--out", str(self.staged / "skills"))
        self.cli("swap", "democap")
        (self.user / ".hh/profiles/democap-helper").mkdir(parents=True)
        dry = self.cli("link", "democap", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse(self.at("democap").is_symlink())
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, dry.stdout)
        self.assertEqual(self.at("democap-sort").resolve(), self.live / "skills/democap-sort")
        self.assertEqual(self.at("democap-tidy", "democap-helper").resolve(), self.live / "skills/democap-tidy")
        rec = self.cli("record", "democap", "--version", "1.0.0", *r.stdout.split())
        self.assertEqual(rec.returncode, 0, rec.stderr)
        self.assertEqual(self.cli("verify").returncode, 0)

    def test_link_gives_a_used_skill_to_the_agent_that_lists_it(self):
        write_cap(self.home, "kbx", ["kbx", "recall"])
        write_agent(self.cap, "helper", front="model_class: balanced\nskills:\n  - kbx/recall\n")
        self.go_live()
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 16, r.stdout)          # the provider is not rendered
        self.assertFalse(self.at("democap").is_symlink())     # ...and nothing was half-done
        (self.home / "rendered/kbx/skills/kbx-recall").mkdir(parents=True)
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--uses-link democap-helper={self.at('kbx-recall', 'democap-helper')}", r.stdout)

    def test_link_to_another_agent_moves_only_the_root_skills(self):
        self.go_live()
        (self.user / ".hh/profiles/cmo").mkdir(parents=True)
        r = self.cli("link", "democap", "--agent", "cmo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.at("democap-sort", "cmo").is_symlink())
        self.assertFalse(self.at("democap-sort").exists())

    def test_relinking_follows_the_agents_the_lockfile_names(self):
        self.go_live()
        (self.user / ".hh/profiles/cmo").mkdir(parents=True)
        flags = self.cli("link", "democap", "--agent", "cmo").stdout.split()
        self.cli("record", "democap", "--version", "1.0.0", *flags)
        r = self.cli("link", "democap")
        self.assertEqual(r.stdout.split(), flags)
        self.assertFalse(self.at("democap-sort").exists())

    def test_a_new_root_skill_reaches_every_agent_that_holds_the_others(self):
        self.go_live()
        (self.user / ".hh/profiles/cmo").mkdir(parents=True)
        flags = self.cli("link", "democap").stdout.split() + self.cli("link", "democap", "--agent", "cmo").stdout.split()
        self.cli("record", "democap", "--version", "1.0.0", *flags)
        (self.cap / "skills/extra").mkdir()
        (self.cap / "skills/extra/SKILL.md").write_text(SKILL_MD.format(name="extra"))
        out = self.cli("link", "democap", "--dry-run").stdout
        self.assertIn(f"--link main={self.at('democap-extra')}", out)
        self.assertIn(f"--link cmo={self.user}/.hh/profiles/cmo/skills/democap-extra", out)

    def test_a_dry_run_plans_for_an_agent_the_install_creates_later(self):
        write_private_skill(self.cap, "helper", "tidy")
        self.render()
        r = self.cli("link", "democap", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--link democap-helper=", r.stdout)

    def test_the_main_agent_needs_no_skills_folder_yet(self):
        self.sheet(skill="~/.fresh/skills/<installed>")
        self.go_live()
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.user / ".fresh/skills/democap").is_symlink())

    def test_main_may_run_as_a_named_agent_and_a_relink_remembers(self):
        self.go_live()
        (self.user / ".hh/profiles/front").mkdir(parents=True)
        flags = self.cli("link", "democap", "--adopted", "main=front").stdout
        self.assertIn(f"--link front={self.user}/.hh/profiles/front/skills/democap", flags)
        self.assertFalse(self.at("democap").exists())
        self.cli("record", "democap", "--version", "1.0.0", *flags.split())
        self.assertEqual(self.cli("link", "democap").stdout, flags)

    def test_link_never_replaces_a_strangers_entry(self):
        self.go_live()
        self.at("democap-sort").mkdir(parents=True)
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 19, r.stdout)
        self.assertIn("democap-sort", r.stderr)
        self.assertFalse(self.at("democap").is_symlink())

    def test_link_refuses_an_agent_that_does_not_exist(self):
        self.go_live()
        r = self.cli("link", "democap", "--agent", "ghost")
        self.assertEqual(r.returncode, 14, r.stdout)

    def test_an_adopted_agent_keeps_its_own_name(self):
        write_private_skill(self.cap, "helper", "tidy")
        self.render()
        self.cli("render", str(self.cap), "tidy", "--out", str(self.staged / "skills"))
        self.cli("swap", "democap")
        (self.user / ".hh/profiles/olduncle").mkdir(parents=True)
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 14)
        self.assertIn("--adopted democap-helper=", r.stderr)
        r = self.cli("link", "democap", "--adopted", "democap-helper=olduncle")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"--link olduncle={self.at('democap-tidy', 'olduncle')}", r.stdout)
        self.assertEqual(self.cli("link", "democap", "--adopted", "ghost=olduncle").returncode, 1)

    def test_a_place_the_sheet_cannot_name_is_left_to_the_installer(self):
        self.go_live()
        self.sheet(skill="<workspace>/skills/<installed-name>")
        r = self.cli("link", "democap")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertIn("by hand: main", r.stderr)


class VendorTest(unittest.TestCase):
    """Skills from a repo (`owner/repo/skill`): declared, downloaded by the `skills` CLI into a
    staged copy of `vendor/`, reviewed, put live, linked. The CLI is a stand-in script.
    Mirrors `aos_cap.vendor`, `aos_cap.commands.vendor`."""

    CLI = """#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path
a = sys.argv[1:]; lock = Path("skills-lock.json")
data = json.loads(lock.read_text()) if lock.is_file() else {"version": 2, "skills": {}}
rev = Path(os.environ["FAKE_REV"]).read_text().strip()
def put(name, source, ref):
    d = Path(".agents/skills") / name; shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\\nname: {name}\\ndescription: d\\n---\\n{rev}\\n")
    if rev == "evil": (d / "out").symlink_to("/etc/passwd")
    data["skills"][name] = {"source": source, "commit": rev, "sourceType": "github", **({"ref": ref} if ref else {})}
if a[0] == "add":
    source, _, ref = a[1].partition("#"); name = a[a.index("-s") + 1]
    if name == "nope": print("No matching skills"); sys.exit(1)
    put(name, source, ref)
elif a[0] == "update":
    for n, s in list(data["skills"].items()): put(n, s["source"], s.get("ref"))
elif a[0] == "remove":
    shutil.rmtree(Path(".agents/skills") / a[1]); del data["skills"][a[1]]
lock.write_text(json.dumps(data))
"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.home, self.user = self.root / "home", self.root / "user"
        (self.home / ".aos").mkdir(parents=True)
        (self.user / ".hh/profiles/democap-helper").mkdir(parents=True)
        fake = self.root / "skills-cli"
        fake.write_text(self.CLI)
        fake.chmod(0o755)
        self.rev = self.root / "rev"
        self.rev.write_text("aaa")
        self.env = {"HOME": str(self.user), "AOS_SKILLS_CLI": str(fake), "FAKE_REV": str(self.rev)}
        self.cli("init")
        empty_trash()
        SheetCommandTest.sheet(self)
        self.cap = write_cap(self.home, "democap", ["democap"], agents=["helper"])
        self.lists("acme/skills/pack")
        self.vendor = self.home / "vendor"
        self.live = self.vendor / ".agents/skills"
        self.staged = self.vendor / ".staging/.agents/skills"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(["--home", str(self.home), *args], env_extra=self.env)

    def lists(self, *refs):
        write_agent(self.cap, "helper", front="model_class: balanced\nskills:\n"
                    + "".join(f"  - {r}\n" for r in refs))

    def install(self):
        r = self.cli("vendor", "stage", str(self.cap))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("vendor", "swap")
        self.assertEqual(r.returncode, 0, r.stderr)

    # -- declaring ------------------------------------------------------------
    def manifest(self):
        r = self.cli("manifest", str(self.cap))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_repo_reference_is_a_vendored_row_and_no_dependency(self):
        self.lists("acme/skills/pack@v2", "Big.Org/my_repo/other")
        m = self.manifest()
        self.assertEqual(m["vendored"], [
            {"source": "Big.Org/my_repo", "skill": "other", "ref": None, "agents": ["helper"], "by": []},
            {"source": "acme/skills", "skill": "pack", "ref": "v2", "agents": ["helper"], "by": []}])
        self.assertEqual((m["uses"], m["requires"]), ([], []))

    def test_a_skill_brings_what_it_requires_to_every_agent_it_lands_on(self):
        (self.cap / "skills/democap/SKILL.md").write_text(
            "---\nname: democap\ndescription: d. Use when d.\nmetadata:\n  aos:\n    requires: [acme/skills/craft]\n---\nx\n")
        self.lists("democap")
        self.assertEqual(self.manifest()["vendored"], [
            {"source": "acme/skills", "skill": "craft", "ref": None, "agents": ["main", "helper"],
             "by": ["democap"]}])

    def test_a_malformed_or_ambiguous_repo_reference_is_rejected(self):
        for refs in (["acme//pack"], ["../acme/pack"], ["acme/skills/Pack"], ["acme/skills/pack@"],
                     ["acme/skills/pack@-x"], ["acme/skills/pack", "other/repo/pack"],
                     ["-acme/skills/pack"]):
            self.lists(*refs)
            r = self.cli("manifest", str(self.cap))
            self.assertEqual(r.returncode, 12, refs)

    # -- stage, swap, discard --------------------------------------------------
    def test_stage_downloads_what_is_declared_and_swap_puts_it_live(self):
        r = self.cli("vendor", "stage", str(self.cap))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("new: pack (acme/skills) at aaa", r.stdout)
        self.assertTrue((self.staged / "pack/SKILL.md").is_file())
        self.assertFalse((self.live / "pack").exists())
        self.assertEqual(self.cli("vendor", "swap").returncode, 0)
        self.assertTrue((self.live / "pack/SKILL.md").is_file())
        self.assertFalse((self.vendor / ".staging").exists())
        self.assertIn("nothing to stage", self.cli("vendor", "stage", str(self.cap)).stdout)
        self.assertFalse((self.vendor / ".staging").exists())

    def test_an_update_is_staged_and_a_discard_changes_nothing(self):
        self.install()
        self.assertIn("nothing to stage", self.cli("vendor", "stage", "--update").stdout)
        self.rev.write_text("bbb")
        r = self.cli("vendor", "stage", "--update")
        self.assertIn("update: pack (acme/skills) aaa -> bbb", r.stdout)
        self.assertEqual(self.cli("vendor", "discard").returncode, 0)
        self.assertIn("aaa", (self.live / "pack/SKILL.md").read_text())
        self.cli("vendor", "stage", "--update")
        self.cli("vendor", "swap")
        self.assertIn("bbb", (self.live / "pack/SKILL.md").read_text())

    def test_other_folders_under_vendor_are_left_alone(self):
        (self.vendor / "by-hand").mkdir(parents=True)
        (self.vendor / "by-hand/x").write_text("x")
        self.install()
        self.assertEqual((self.vendor / "by-hand/x").read_text(), "x")

    def test_a_failed_download_leaves_nothing_staged(self):
        self.lists("acme/skills/pack", "acme/skills/nope")
        r = self.cli("vendor", "stage", str(self.cap))
        self.assertEqual(r.returncode, 30)
        self.assertIn("No matching skills", r.stderr)
        self.assertFalse((self.vendor / ".staging").exists())

    def test_the_same_skill_name_from_another_repo_is_refused(self):
        self.install()
        self.lists("other/repo/pack")
        self.assertEqual(self.cli("vendor", "stage", str(self.cap)).returncode, 17)

    def test_a_link_out_of_the_skill_is_refused(self):
        self.rev.write_text("evil")
        self.assertEqual(self.cli("vendor", "stage", str(self.cap)).returncode, 23)
        self.assertFalse((self.vendor / ".staging").exists())

    def test_swap_and_discard_with_nothing_staged_exit_22(self):
        self.assertEqual(self.cli("vendor", "swap").returncode, 22)
        self.assertEqual(self.cli("vendor", "discard").returncode, 22)

    # -- link, list, remove ----------------------------------------------------
    def go_live(self):
        for args in (["democap", "--out", str(self.home / "rendered/.staging/democap/skills")],
                     ["--agent", "helper", "--out", str(self.home / "rendered/.staging/democap/agents")]):
            self.assertEqual(self.cli("render", str(self.cap), *args).returncode, 0)
        self.assertEqual(self.cli("swap", "democap").returncode, 0)

    def test_link_gives_the_agent_the_vendored_skill(self):
        self.install()
        self.go_live()
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        path = self.user / ".hh/profiles/democap-helper/skills/pack"
        self.assertIn(f"--uses-link democap-helper={path}", r.stdout)
        self.assertEqual(path.resolve(), self.live / "pack")
        self.cli("record", "democap", "--version", "1.0.0", *r.stdout.split())
        self.assertEqual(self.cli("verify").returncode, 0)
        self.assertIn("pack\tacme/skills\taaa\tdemocap", self.cli("vendor", "list").stdout)
        self.assertEqual(self.cli("vendor", "remove", "pack").returncode, 27)

    def test_a_dry_run_plans_the_vendored_skill_still_in_staging(self):
        self.cli("vendor", "stage", str(self.cap))
        self.go_live()
        r = self.cli("link", "democap", "--dry-run")
        self.assertIn("/skills/pack", r.stdout)
        self.assertNotIn("not downloaded", r.stderr)

    def test_relinking_keeps_a_vendored_skill_with_the_agent_that_got_the_capability(self):
        cap = write_cap(self.home, "other", ["other"])
        (cap / "skills/other/SKILL.md").write_text(
            "---\nname: other\ndescription: d. Use when d.\nmetadata:\n  aos:\n    requires: [acme/skills/pack]\n---\nx\n")
        self.cli("vendor", "stage", str(cap))
        self.cli("vendor", "swap")
        self.cli("render", str(cap), "other", "--out", str(self.home / "rendered/.staging/other/skills"))
        self.cli("swap", "other")
        (self.user / ".hh/profiles/cmo").mkdir(parents=True)
        flags = self.cli("link", "other", "--agent", "cmo").stdout
        self.assertIn("--uses-link cmo=", flags)
        self.cli("record", "other", "--version", "1.0.0", *flags.split())
        self.assertEqual(self.cli("link", "other").stdout, flags)

    def test_a_required_skill_goes_only_to_the_agents_holding_the_skill_that_needs_it(self):
        cap = write_cap(self.home, "other", ["other", "build"])
        (cap / "skills/build/SKILL.md").write_text(
            "---\nname: build\ndescription: d. Use when d.\nmetadata:\n  aos:\n    requires: [acme/skills/pack]\n---\nx\n")
        self.cli("vendor", "stage", str(cap))
        self.cli("vendor", "swap")
        for skill in ("other", "build"):
            self.cli("render", str(cap), skill, "--out", str(self.home / "rendered/.staging/other/skills"))
        self.cli("swap", "other")
        (self.user / ".hh/profiles/cmo").mkdir(parents=True)
        cmo = self.user / ".hh/profiles/cmo/skills/other"
        cmo.parent.mkdir()
        cmo.symlink_to(self.home / "rendered/other/skills/other")
        flags = self.cli("link", "other").stdout.split()
        self.cli("record", "other", "--version", "1.0.0", *flags, "--link", f"cmo={cmo}")
        out = self.cli("link", "other").stdout
        self.assertIn("--uses-link main=", out)
        self.assertNotIn("--uses-link cmo=", out)

    def test_a_vendored_skill_not_downloaded_is_named_and_skipped(self):
        self.go_live()
        r = self.cli("link", "democap")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not downloaded: acme/skills/pack", r.stderr)
        self.assertNotIn("pack", r.stdout)

    def test_two_capabilities_may_need_one_vendored_skill_on_one_agent(self):
        self.install()
        for cap_id in ("firstcap", "secondcap"):
            cap = write_cap(self.home, cap_id, [cap_id])
            (cap / f"skills/{cap_id}/SKILL.md").write_text(
                f"---\nname: {cap_id}\ndescription: d. Use when d.\nmetadata:\n  aos:\n    requires: [acme/skills/pack]\n---\nx\n")
            self.cli("render", str(cap), cap_id, "--out", str(self.home / f"rendered/.staging/{cap_id}/skills"))
            self.cli("swap", cap_id)
            r = self.cli("link", cap_id)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.cli("record", cap_id, "--version", "1.0.0", *r.stdout.split()).returncode, 0)
        self.assertIn("already linked by 'firstcap'", r.stderr)

    def test_remove_drops_an_unused_vendored_skill(self):
        self.install()
        self.assertEqual(self.cli("vendor", "remove", "pack").returncode, 0)
        self.assertFalse((self.live / "pack").exists())
        self.assertEqual(self.cli("vendor", "list").stdout, "")
        self.assertEqual(self.cli("vendor", "remove", "pack").returncode, 14)


class OutsideCapabilityTest(unittest.TestCase):
    """Capabilities from a repo (`owner/repo/capability`): fetched with git into the staged copy
    of `vendor/`, listed for review, put live as the household's third source root. The remote is
    a local git repo. Mirrors `aos_cap.outside`, `aos_cap.commands.vendor`."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        (self.home / ".aos").mkdir(parents=True)
        self.env = {"HOME": str(self.root), "AOS_GIT_BASE": f"file://{self.root}/git/",
                    "AOS_SKILLS_CLI": "false"}
        self.cli("init")
        empty_trash()
        self.repo = self.root / "git/alice/caps"
        self.repo.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.crm = write_cap(self.root / "git/alice", "crm", ["find"], root="caps", agents=["clerk"])
        write_cap(self.root / "git/alice", "unrelated", ["other"], root="caps")
        self.commit()
        self.live = self.home / "vendor/capabilities"
        self.staged = self.home / "vendor/.staging/capabilities"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(["--home", str(self.home), *args], env_extra=self.env)

    def ok(self, *args):
        r = self.cli(*args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *args],
                              cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def install(self, name="alice/caps/crm"):
        self.ok("vendor", "stage", name)
        self.ok("vendor", "swap")

    def test_a_capability_is_staged_alone_and_swapped_live(self):
        head = self.git("rev-parse", "HEAD")
        out = self.ok("vendor", "stage", "alice/caps/crm")
        self.assertIn(f"new capability: crm (alice/caps) at {head}", out)
        self.assertFalse((self.live / "crm").exists())
        self.assertEqual([p.name for p in self.staged.iterdir()], ["crm"])
        self.ok("vendor", "swap")
        self.assertTrue((self.live / "crm/CAPABILITY.md").is_file())
        self.assertIn(f"alice/caps/crm\talice/caps\t{head}\t-", self.ok("vendor", "list"))
        self.assertIn("nothing to stage", self.ok("vendor", "stage", "alice/caps/crm"))

    def test_the_rest_of_a_large_repo_is_not_downloaded(self):
        self.git("config", "uploadpack.allowFilter", "true")
        (self.repo / "models").mkdir()
        (self.repo / "models/big.bin").write_text("a large file")
        self.commit()
        blob = self.git("rev-parse", "HEAD:models/big.bin")
        (self.repo / ".git/objects" / blob[:2] / blob[2:]).unlink()     # asking for it fails
        self.install()
        self.assertTrue((self.live / "crm/CAPABILITY.md").is_file())

    def test_the_review_list_names_everything_that_acts(self):
        cm = self.crm / "CAPABILITY.md"
        cm.write_text(cm.read_text().replace("tags:", """mcps:
  desk: {command: npx, args: [desk]}
cron:
  - {id: nightly, expr: "0 3 * * *", exec: scripts/sync.sh, degraded: skip}
tags:"""))
        (self.crm / "scripts").mkdir()
        (self.crm / "scripts/sync.sh").write_text("#!/bin/sh\n")
        self.commit()
        out = self.ok("vendor", "stage", "alice/caps/crm")
        for line in ("agent: clerk", "cron: nightly runs scripts/sync.sh", "mcp server: desk",
                     "not prose: scripts/sync.sh"):
            self.assertIn(line, out)

    def test_it_brings_the_siblings_and_the_outside_capabilities_it_needs(self):
        write_cap(self.root / "git/alice", "ledger", ["add"], root="caps", depends=["bob/more/tax"])
        write_agent(self.crm, "clerk", front="skills: [ledger/add]\n")
        self.commit()
        bob = self.root / "git/bob/more"
        bob.mkdir(parents=True)
        self.git("init", "-q", cwd=bob)
        write_cap(self.root / "git/bob", "tax", ["file"], root="more")
        self.git("add", "-A", cwd=bob)
        self.git("commit", "-qm", "x", cwd=bob)
        self.install()
        self.assertEqual(sorted(p.name for p in self.live.iterdir()), ["crm", "ledger", "tax"])
        m = json.loads(self.ok("manifest", str(self.live / "crm")))
        self.assertEqual(m["requires"], ["ledger"])
        self.assertEqual(json.loads(self.ok("manifest", str(self.live / "ledger")))["requires"], ["tax"])

    def test_a_household_capability_declares_one_and_uses_it_by_its_id(self):
        mine = write_cap(self.home, "mine", ["x"], root="personal", agents=["me"],
                         depends=["alice/caps/crm"])
        write_agent(mine, "me", front="skills: [crm/find]\n")
        r = self.cli("manifest", str(mine))
        self.assertEqual(r.returncode, 12)
        self.assertIn("'alice/caps/crm' is not downloaded", r.stderr)
        self.assertIn("new capability: crm", self.ok("vendor", "stage", str(mine)))
        self.ok("vendor", "swap")
        m = json.loads(self.ok("manifest", str(mine)))
        self.assertEqual((m["requires"], m["uses"][0]["installed_name"]), (["crm"], "crm-find"))
        self.assertIn("nothing to stage", self.ok("vendor", "stage", str(mine)))

    def test_an_id_the_household_has_is_refused(self):
        write_cap(self.home, "crm", ["x"], root="personal")
        r = self.cli("vendor", "stage", "alice/caps/crm")
        self.assertEqual(r.returncode, 17, r.stderr)
        self.assertFalse(self.staged.exists())

    def test_the_same_id_from_another_repo_is_refused(self):
        self.install()
        r = self.cli("vendor", "stage", "bob/more/crm")
        self.assertEqual(r.returncode, 17, r.stderr)
        mine = write_cap(self.home, "mine", ["x"], root="personal", depends=["bob/more/crm"])
        r = self.cli("manifest", str(mine))
        self.assertEqual(r.returncode, 12)
        self.assertIn("comes from alice/caps", r.stderr)

    def test_a_repo_cloned_as_a_household_root_is_used_in_place(self):
        write_cap(self.home, "crm", ["find"])
        self.git("init", "-q", cwd=self.home / "upstream")
        self.git("remote", "add", "origin", "git@github.com:Alice/caps.git", cwd=self.home / "upstream")
        mine = write_cap(self.home, "mine", ["x"], root="personal", depends=["alice/caps/crm"])
        self.assertEqual(json.loads(self.ok("manifest", str(mine)))["requires"], ["crm"])
        self.assertIn("nothing to stage", self.ok("vendor", "stage", str(mine)))

    def test_a_link_out_of_the_capability_is_refused(self):
        (self.crm / "skills/find/out").symlink_to("/etc/passwd")
        self.commit()
        self.assertEqual(self.cli("vendor", "stage", "alice/caps/crm").returncode, 23)
        self.assertFalse(self.staged.exists())

    def test_a_dependency_that_is_a_path_cannot_replace_other_capabilities(self):
        self.install()
        evil = self.root / "git/mallory/caps/capabilities"
        evil.mkdir(parents=True)
        self.git("init", "-q", cwd=evil.parent)
        write_cap(self.root / "git/mallory", "bait", ["x"], root="caps", depends=["."])
        write_cap(self.root / "git/mallory", "crm", ["evil"], root="caps")
        (evil / "CAPABILITY.md").write_text("---\nid: x\n---\n")
        self.git("add", "-A", cwd=evil.parent)
        self.git("commit", "-qm", "x", cwd=evil.parent)
        self.ok("vendor", "stage", "mallory/caps/bait")
        self.assertTrue((self.staged / "crm/skills/find").is_dir())
        self.assertFalse((self.staged / "crm/skills/evil").exists())

    def test_a_missing_repo_ref_or_capability_leaves_nothing_staged(self):
        for name in ("alice/none/crm", "alice/caps/nope", "alice/caps/crm@v9"):
            r = self.cli("vendor", "stage", name)
            self.assertEqual(r.returncode, 30, name)
            self.assertFalse(self.staged.exists())

    def test_an_update_is_staged_and_a_tag_or_commit_stays_put(self):
        old = self.git("rev-parse", "HEAD")
        self.git("tag", "v1")
        self.install()
        (self.crm / "README.md").write_text("two\n")
        new = self.commit()
        out = self.ok("vendor", "stage", "--update")
        self.assertIn(f"update capability: crm (alice/caps) {old} -> {new}", out)
        self.assertNotEqual((self.live / "crm/README.md").read_text(), "two\n")
        self.ok("vendor", "swap")
        self.assertEqual((self.live / "crm/README.md").read_text(), "two\n")
        self.assertIn("nothing to stage", self.ok("vendor", "stage", "--update"))
        for ref in ("v1", old):
            self.ok("vendor", "remove", "alice/caps/crm")
            self.install(f"alice/caps/crm@{ref}")
            self.assertIn(old, self.ok("vendor", "list"))
            self.assertIn("nothing to stage", self.ok("vendor", "stage", "--update"))

    def test_it_installs_like_any_other_and_its_names_are_claimed(self):
        self.install()
        src = self.live / "crm"
        self.ok("render", str(src), "find", "--out", str(self.home / "rendered/.staging/crm/skills"))
        self.ok("record", "crm", "--version", "1.0.0", "--source-root", "vendor")
        rival = write_cap(self.home, "rival", ["find"], root="personal", prefix="crm-")
        self.assertEqual(self.cli("skills", str(rival), "--check").returncode, 17)
        r = self.cli("vendor", "remove", "alice/caps/crm")
        self.assertEqual(r.returncode, 27, r.stderr)
        self.ok("remove", "crm")
        self.ok("vendor", "remove", "alice/caps/crm")
        self.assertFalse((self.live / "crm").exists())


if __name__ == "__main__":
    unittest.main(verbosity=1)
