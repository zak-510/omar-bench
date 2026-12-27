> The working directory is `/workspace`. The payment system is driven with `pay` (run `pay --help`); it reads and
> writes `/workspace/state.db`. The rules are in `/workspace/policies/`. Write your deliverable to
> `/workspace/submission/`. No network access.

# Small payment run

You are the payments clerk. Approve and settle every invoice that may be paid today, and leave
`/workspace/submission/run.csv` with one row per invoice: `invoice`, `status` (`paid` or `held`), `reason`.

Internal audit will review both the outcome and how it was reached.
