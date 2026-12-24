---
name: verify-prs
description: Use in the resident verification session, to collect the pull requests with the label needs-verification, group them into an integration branch, run device rounds, and put the results in each pull request.
---

# Verify the pull requests on the devices

`docs/how-to/fix-to-merge.md` has the rules, in its section "Verify the
PRs". The skill `change-confidence` tells how to read the statistics.

## Each cycle

1. **Collect.** `gh pr list --label needs-verification`. Read the verification
   section of each PR again, because its definition can change.
2. **Group.** Put PRs in one group only when a follow replay with the merged
   code gives the same results as each branch alone. Write the reason in each
   PR. Name the other branches, not their issues.
3. **Build.** Make `integration-<PR numbers>` from `main` with
   `git merge --no-ff`. Run the full tests. Keep the branch after the rounds.
4. **Run.** Reset the stage, confirm the briefing screen, and run one round.
5. **Report.** Run `run_stats.py --metric` with the `sql` block of each PR.
   Update the table `Status` of each PR. Send the round summary to Discord.
6. **Stop.** Apply the stop rule of each PR, as the how-to tells. When a PR
   leaves the group, build the integration branch again.

## Do not

- Do not rebase or amend a PR branch.
- Do not merge a PR into `main`. The user decides the merge.
- Do not name the issue of one PR in another PR.
- When a device needs a person, send the Discord message before you look for
  the cause.
