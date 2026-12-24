# Take a fix from a branch to a merge

> Type: how-to—must match the current workflow

The project uses GitHub flow. `main` is the only long-lived branch. Each fix
gets a branch and a pull request (PR) against `main`. The merge of the PR
closes the issue.

Three parties take part:

| Party | Work |
|---|---|
| The user | Gives the idea of the fix. Reads the PR and its device data, and decides the merge. |
| The implementation session | Makes the fix, tests it, replays it, and opens the PR. |
| The verification session | A resident session. It collects the PRs to verify, runs them on the devices, and puts the results in each PR. |

The skill `open-fix-pr` has the steps of the implementation session. The
skill `verify-prs` has the steps of the verification session. This document
has the rules that both skills use.

## Start the branch

- Start the branch from the latest `main`. Name it `fix-<topic>`, for example
  `fix-stall-taps`.
- One branch closes one issue.
- Write each commit message with the skill `commit-message`.
- Write the failing test first. When a run shows the failure, add a follow
  replay of that run. `docs/how-to/run-analysis.md` tells how.

## Keep the commits that have device runs

The statistics find the runs of a change by its commit. A run records the
commit of its code, and `run_stats.py` takes a run as a sample of a change when
the run contains the commit. A rebase or an amend makes new commits, so the
runs of the old commits stop being samples of the change.

- Before the first device run of a commit, you can rebase the branch on
  `main`.
- After the first device run, do not rebase, amend, or force-push the branch.
  To take a later `main`, merge `main` into the branch.

## Open the PR

1. Run the full tests, `pyright`, and `ruff`.
2. Ask the user before you push. Push the branch.
3. Open the PR against `main`. Use the title of the main commit.
4. Write the body with the skill `pr`, and add the verification section
   below. End the body with `Closes #N`.
5. Add the label `needs-verification`.

Name only the issue of this PR in the body. GitHub links each issue that a
body names, and the link stays after you remove the name.

### The verification section

The failure definition often becomes clear only while you make the fix. So
the PR holds it, not the issue. The definition can change during the
verification. The verification session reads it again before each round, and
the statistics read the stored runs again, so a change needs no new runs.

The section has these parts:

- **Failure:** one sentence that tells what a failed run shows.
- **Metric:** one `sql` block, as `docs/how-to/run-statistics.md` tells. Its
  line `-- contains:` names the last commit of the fix.
- **Stop:** when the rounds stop. Two examples:
  - A confidence of 0.95 for both priors, or one failure.
  - 10 runs, and no base metric is worse.
- **Status:** a table that the verification session updates after each round.

## Verify the PRs

The verification session repeats these steps.

### Collect and group

1. List the PRs with the label `needs-verification`:
   `gh pr list --label needs-verification`.
2. Put PRs in one group only when the risk is low that they change the
   results of each other. The evidence: a follow replay with the merged code
   gives the same results as each branch alone, on the evidence runs of each
   PR.
3. Write the reason in the body of each PR of the group. Name the other
   branches. Do not name their issues.

### Make the integration branch

1. Start the branch from `main`. Name it `integration-<PR numbers>`, for
   example `integration-151-152`.
2. Merge each PR branch with `git merge --no-ff`. Do not rebase a PR branch.
   Write each merge message with the skill `commit-message`. When two branches
   conflict, write the resolution in the merge message.
3. Run the full tests on the result.
4. Keep the integration branch after the rounds. Its merge commits are the
   versions of its runs. When git loses them, the statistics cannot find the
   runs.

### Run the rounds

1. Make a folder for the series in `data/experiments/`, with the tools of the
   rounds.
2. Before each round, reset the stage and confirm the briefing screen.
3. Run the round on the integration branch.
4. Get the statistics of each PR with its metric: put the `sql` block of the
   PR in a file and give it to `run_stats.py --metric`.
5. Update the table `Status` of each PR. Send the round summary to Discord.

When a device needs a person, send the Discord message first, and then look
for the cause.

### Stop a PR

- **The stop rule of the PR holds:** remove `needs-verification`, add
  `verified`, add a comment with the result, and tell the user.
- **A run of the PR fails:** remove `needs-verification`, add
  `verification-failed`, add a comment with the failed run, and tell the user.
- **The PR gets a new commit:** make the integration branch again. Change
  `-- contains:` of the metric to the new commit. The runs of the earlier
  commits do not count for the new commit.

When a PR leaves the group, make the integration branch again from the other
PRs. Their runs stay samples, because the new integration branch contains the
same commits.

## Merge

The user decides the merge.

1. Merge the PR branch into `main` on your computer with
   `git merge --no-ff`. Write the message with the skill `commit-message`. Do
   not use the merge button of GitHub: its message does not follow the rules
   of the skill.
2. When a branch that merged before conflicts, use the resolution of the
   integration branch.
3. Run the full tests. Ask the user, and push `main`.

GitHub marks the PR as merged and closes the issue of `Closes #N`. Delete the
PR branch after the merge: `main` now holds its commits, so its runs stay
samples.

A working document in `docs/roadmaps/` goes before the merge that closes its
issue, as `CLAUDE.md` tells.
