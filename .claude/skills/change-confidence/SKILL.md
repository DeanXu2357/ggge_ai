---
name: change-confidence
description: Use when a report of scripts/statistics/run_stats.py must be explained, or when someone asks from the device runs in data/runs/ if a change or a fix works, how sure that is, if it can be applied, or if its issue can be closed. Also use before a confidence, a failure rate or a count of runs goes into an issue or a commit message.
---

# Explain the confidence in a change

A confidence is only as good as its samples. So examine the samples before
you read the confidence. When a step fails, tell the user what it shows, and
do not give a later number as evidence.

`docs/how-to/run-statistics.md` tells how to write the metric and what each
line means. `docs/explanation/change-confidence.md` has the reasoning, the
premises and the formulas. Do not calculate a number again by hand.

## Get the report

```sh
uv run python scripts/statistics/run_stats.py --issue NUMBER
```

In a worktree, add `--runs` with the path of `data/runs` in the main checkout.
When the issue has no metric, write it with the user first. The definition of
the failure is a decision of the user.

## Steps

### 1. Does each group have samples?

Read the first table. When a group has 0 samples, find the cause in its row.
For `wrong records`, also read the reasons in `Runs left out`:

| Group with 0 samples | Its row shows | Cause | Next |
|---|---|---|---|
| with the change | 0 runs of a known version | No finished run has the commit | Do device runs |
| with the change | `wrong records` | The runs did not write what the metric reads | Do `--check`. Examine the start options and the names in the metric |
| without the change | 0 runs of a known version | Each run has the commit | There is no baseline in the runs |
| without the change | `wrong records`, and the reason names a record of the metric | The record possibly came with the change, so no old run can have it | Use records that the old runs also have, or compare old and new code in a re-execution |
| without the change | `wrong records`, and the reason names a different record, such as no `spans.jsonl` | The runs are too old for the base metrics | Do runs of a later version that does not have the change |
| without the change | `other environment` | The game version, the stage, the path or the platform changed | Do runs of an old version in the new environment |

Without a baseline, only the limit of the failure rate has a value. It tells
how frequent the failure can still be, and not that the change helped.

### 2. Are the runs that are left out like the samples?

The comparison assumes this. Compare `wrong records` between the groups, and
read the reasons in `Runs left out`:

- The reason is the version, such as no `spans.jsonl` in old runs. The samples
  are then only the newer versions. Tell the user which versions are absent.
- The reason is a stop, such as no `act` record. When these runs have the
  change, the change can be the cause. Read their `run.log` before you go on.

### 3. Did runs stop early?

A run that stopped early has one of three results, by the time of the stop:

| Stop | Result in the report |
|---|---|
| Before the first gesture | Left out, because it has no `act` record |
| Later, without the failure | A run without the failure, except when the metric gives an empty `failed` |
| After the failure | A run with the failure |

The second one makes a change look better or worse than it is. The line
`stopped early, but counted as a run without the failure` gives its count for
each group. When a count is not 0, find out if the situation was over before
the stop. If you cannot tell, make the metric give an empty `failed` for these
runs, and give the user both results.

### 4. Did the situation occur equally often?

Compare `triggered` with `runs` for the two groups. When the shares are far
apart, the change can alter the situation and not the failure.

### 5. What do the numbers say?

- Compare each confidence with its prior, and not with 0.
- Two values of `fixed` that are far apart tell that the prior decides. More
  runs are necessary.
- Read the limit of the failure rate also when `fixed` is high.
- `fixed` is 0 after one failure with the change. Then read only `lower`.

### 6. Did something else become worse?

Compare `completed`, `run_minutes`, `errors` and `warnings` of the two groups.

### 7. Is the difference from this change?

Take the versions from the table of the versions, and read their subjects:

```sh
git log --no-walk --format='%h %s' VERSION VERSION ...
```

- A version without the change can have a different fix for the same failure.
- A later version can have removed the change.
- Each version with the change also has other commits. Only a re-execution, or
  a difference that starts with the first version, points to the change.

## Tell the result

Give each of these parts, also when a part is empty:

1. **Samples**: the count of each group, the runs that are left out with the
   reason, and the runs that stopped early.
2. **The runs show**: the claim, with its confidence and its prior.
3. **The runs do not show**: the claims that a reader could take from the
   numbers, but that a step above does not support.
4. **Missing**: what can settle the open points, such as more runs, a
   different metric or a re-execution.
5. **Recommendation**: apply or not, and close the issue or not, by the table
   in `docs/explanation/change-confidence.md`. The level of confidence and the
   acceptable failure rate are decisions of the user, not numbers from math.
   The level balances two costs: accepting a change that does not work, and
   doing more runs. When they are not settled, say so, and offer the starting
   choice in `N12` of `docs/explanation/change-confidence.md` (0.95: at most 1
   wrong decision in 20, to adjust later from how often closed issues fail
   again).
