# Stage 3 — Map

Each clustered artifact → its package primitive:

| found on the harness | becomes |
|---|---|
| skill folder | `skills/<id>/` (root, or `agents/<agent>/skills/<id>/` when one agent loaded it) |
| scheduled job | `cron[]` — neutral 5-field `expr`; prompt body → the `prompt_ref` file |
| agent/profile | `agents/<name>/AGENTS.md` — neutral fields only; dropped harness tuning → GAP if load-bearing |
| persona/identity fragment | context content in the relevant skill or the agent's `AGENTS.md` body |
| KB conventions | `kb/` templates + `kb.zones` / `kb.writes` |
| script a job runs | shipped file the cron job's prompt invokes |
| inline secret | `{store, key}` reference + GAP entry |
| maps to nothing | GAP entry |

Two artifacts competing for one slot = drift: pick the live one, GAP the other.
