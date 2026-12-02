> [!WARNING]  
> I have not yet reviewed this code and it might be simply bad and ugly code generated with a coding agent 

# DVD/NET → agama-installer migration proposal (Tumbleweed x86_64, build 20261014)

Open `index.html` for the report.

| File | Content |
|------|---------|
| `index.html` | Report: classification, plan, caveats, per-testsuite tables with job links |
| `proposed-agama-scenarios.yaml` | Scenarios to add to `opensuse-Tumbleweed-agama-installer-x86_64` (needs the anchors of the job group, not standalone) |
| `data/opensuse_tumbleweed.proposed.yaml` | Full job group with the moves applied |
| `diff-{NET,DVD}-vs-agama.txt` | `testsuite-diff -all` on the current job group |
| `diff-{NET,DVD}-vs-agama.proposed.txt`, `diff-agama-before-vs-after.txt` | `testsuite-diff` on the proposal |
| `data/overview*.json`, `data/jobs*.json` | o3 overview / job API dumps (DVD, NET, BCI, agama) |
| `data/logs*/<id>.sched` | `scheduling` lines of each job's `autoinst-log.txt` |
| `data/schedules.json`, `data/classification.json` | Intermediate / final data |
| `migration-picker/` | Interactive containerized web app (`http://127.0.0.1:8081`) + `picker-container-tool` for reviewing/applying ambiguous & risky migration decisions |
| `ux-agent.md` | Reusable custom agent definition for **UX Agent** (ready to copy to `~/.copilot/agents/ux-agent.md` or `.github/agents/ux-agent.md`) |

Regenerate (from `docs/`, data already downloaded):

```sh
python3 analyze.py && python3 classify.py && python3 make_snippet.py && python3 build_html.py
```

Run the interactive Migration Picker container app:

```sh
./migration-picker/picker-container-tool status   # or build / start / restart / test
```

