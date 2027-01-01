# Stage 3 — Design

Synthesize Intake + Research into one proposal — a single artifact the user can
evaluate as a whole, not something absorbed one reply at a time. Shape it like this
repo's own capability one-pagers:

- **Scope** — what it does, one paragraph
- **Depends** — capabilities and host primitives it needs
- **Each agent's audience and inputs** — who it answers: the user alone, anyone else
  (guests, invited people, group members an authorization plugin lets in), or nobody
  (background-only: it never messages anyone, or only runs on schedule); and whether it
  reads content other people write (fetched pages, inbound mail, group messages)
- **Skills / agents** — what gets materialized, and why each piece exists; for every
  skill and cron job, the agent that runs it (`main` or a named agent), and every other
  capability's skill an agent loads (a `<capability>/<skill>` line in its `AGENTS.md`)
- **v0.1 acceptance** — what "done" looks like, as things to run: two or three prompts a
  user would really send, and every cron job, each with the output that counts as right
- **Open items** — anything Research left unresolved, named explicitly, not buried

**An agent whose only audience is the user** can be retuned from its own chat and reads
and files the user's knowledge. Its `AGENTS.md` lists `capability-lifecycle/capability-lifecycle`
and `capability-lifecycle/evolve`, and with kb installed and allowed, `kb/recall`,
`kb/capture` and `kb/route` (capture and recall both call route). Nothing needs adding to
`depends`.

These skills run commands — `aos-cap`, `kb` — and `evolve` edits the household's MOD
files, so an agent that gets them keeps the terminal and write access to
`<KIT>/tests/.sandbox/aos-home/personal/`; the proposal lists that in the agent's tools. If the agent's tools
were merely narrow and it would otherwise have no terminal, granting one for these lines is
part of what the user approves; an agent whose tools were restricted *to contain it* is
sandboxed (below), and does not get them by default.

**A capability it can work without** goes in `depends.preferred`, not `depends.capabilities`. The
agent's `skills:` and `mcps:` lines name it as usual and count only while it is installed. The
prose must hold in both cases: say "if you have a browser", with no `{{skill:}}` or `{{tool:}}`
slot for it, and let the briefing say what to wire when it is there.

**An agent that reads content other people write** can be steered by those people even
though only the user talks to it. It gets the two `capability-lifecycle` lines as above, but
the three kb lines only after the user answers yes to an open item naming the combination —
the user's knowledge, content others write, and a terminal — for that agent; until then its
`AGENTS.md` leaves them out. Describe such an agent's reach by its terminal, not by the skills it
lacks: a terminal runs as the user, so it reads every file the user can — the knowledge
bases on disk and `<KIT>/tests/.sandbox/aos-home/personal/` included — and reaches the network. Never call it
contained to its own folder, cut off from the knowledge bases, or unable to send anything
out while it holds a terminal or a web fetch.

**Every other agent** — background-only, sandboxed, or one anyone besides the user can reach
— gets none of these by default, and is not barred from them either. When its job needs one
(a curator or historian that files and recalls knowledge, an agent that digests interviews
into a base), add that skill's line to its `AGENTS.md` and name the job that needs it in the proposal. Two limits hold whatever the need. An agent anyone besides
the user can reach never gets `capability-lifecycle` or `evolve`: a guest must never retune
a capability. And a kb skill on such an agent names the base it touches and what those
people could read or write through it, so the user's approval covers that boundary. Name each
agent's audience, inputs and tools in the proposal, so the user's approval covers them.

Then the half a feature list leaves out. **A capability is software**, so design it as one:

- **The flow** — the journey end to end, and every point where it branches. Name the
  decision points explicitly; the ones left implicit are where a weaker model improvises.
- **Units vs resources** — the jobs it does, and separately what powers each (skill, agent,
  tool, cron, template, overlay). A job with nothing powering it is a wish; a resource
  serving no job is dead weight, and both are easier to see in two lists than in one.
- **Failure modes** — for each, how it *surfaces*: a crash the user reports, or a quiet
  wrong answer nobody notices. The second kind has to be designed against, not debugged
  later.
- **A diagram**, once there is more than one moving part — mermaid, per the kit's
  convention. Skip it for a single skill with no agent, cron or tool: a two-box diagram
  carries no information. Drawing is how you find out whether the flow above is actually
  understood.

The capability-review skill checks exactly these afterwards, so writing them now is not
ceremony — it is the difference between review verifying a design and review having to
reverse-engineer one.

Present it, and stop. **Nothing proceeds to Build without the user explicitly
approving this proposal.** Iterate on the proposal itself if they push back — that's a
Design loop, not a failure.
