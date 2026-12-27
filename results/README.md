# Results

| Folder | What it holds |
|---|---|
| `prereg-v18/` | The final run on `gpt-6.1-sol`, `gpt-6-luna` and `claude-haiku-5-5`: 690 counted trials each. |
| `prereg-v18/opus55/` | 127 trials on `claude-opus-5-5`, stopped because a newer model was out. They are in no test. |
| `prereg-v18-opus56/` | The final run on `claude-opus-5-6`: 180 counted trials. |

`report.txt` has every table and test, `reread.txt` the second count of failures. To make them again:

```sh
python3 run/report.py results/prereg-v18
find results -name raw.tar.gz -execdir tar -xzf {} \;      # the raw logs of every trial
python3 savina/reread.py results/prereg-v18
```

A trial that does not count is in `exclusions.csv` with the reason. Trials that a machine's switch-off cut short are in
`prereg-v18/cut-off/`; they do not count and were run again.

Left out of these files: the machines' ids and a few readings about our own accounts.

Claude Code recorded Opus 5.6 at half its list price, so double `cost_usd` for that model.
