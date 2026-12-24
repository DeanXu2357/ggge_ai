---
name: open-fix-pr
description: Use when a fix branch is ready for device verification, when you open or update the pull request of a fix, or when you add commits to a fix branch that has device runs.
---

# Open the pull request of a fix

`docs/how-to/fix-to-merge.md` has the rules. Read its sections "Keep the
commits that have device runs" and "Open the PR" before you start.

## Steps

1. Check that the branch starts from `main` and closes one issue.
2. Run the full tests, `pyright`, and `ruff`. Report each failure to the
   user, and do not go on.
3. Ask the user before you push. Push the branch.
4. Open the PR against `main`:
   - Title: the subject of the main commit.
   - Body: the template of the skill `pr`, then the verification section.
   - Last line: `Closes #N`.
5. Add the label `needs-verification`.

## The verification section

Write the four parts that the how-to names: Failure, Metric, Stop and
Status. When the user has not decided the failure or the stop rule, write
your proposal and mark it `pending ruling`.

## Do not

- Do not name another issue in the body. GitHub keeps the link after you
  remove the name.
- Do not rebase, amend, or force-push a branch after its first device run.
  Merge `main` into it instead.
- Do not merge the PR. The user decides the merge.
