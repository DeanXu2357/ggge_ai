# How to judge that a change works

> Type: explanation—check the status note against reality

Chinese version: [change-confidence.zh-TW.md](change-confidence.zh-TW.md). The
two versions have the same sections. Change both in one commit.

> **Status note (2026-12-23):** `scripts/statistics/run_stats.py` calculates
> steps 2 to 7. The issue of the change defines step 1. For step 8,
> the report has only the table of the versions, and a re-execution is separate
> work. The level of confidence for step 9 has a starting choice, [N12](#n12).
> The failure rate that is acceptable in a closed issue is open.

The text has no values. A mark such as [N3](#n3) points to the last section,
which gives the value for one example and tells how to calculate it.

## The question

A change is made against one failure. After some device runs, three different
claims are possible:

| Claim | Says | Shown by |
|---|---|---|
| Lower | The failure rate with the change is lower than without it | Step 7 |
| Fixed | The failure does not occur again | Steps 3 to 6 |
| Cause | The change is the reason, and not a different commit | Step 8 |

"Fixed" says more than "lower", so it needs more evidence. "Cause" is a
different question. No count of runs can answer it.

## The idea

Assume that the change does nothing. Then calculate how probable the result of
the new runs is. The less probable it is, the weaker the assumption becomes.

This is only the start. A result that is improbable by luck must also be
probable for a different reason, and the answer depends on what you believed
before the runs. The steps below add these parts.

## Which runs are samples

Nobody selects single runs. The issue gives the commit of the change and the
records that its metric needs. Each run then goes through the same steps:

1. The code of the run is known. The run ended, and had no uncommitted
   changes.
2. The run is in one of two groups. It has the change when its version
   contains the commit. If not, it is without the change. There is no third
   group.
3. The log and the spans of the run have each record that the metric and the
   base metrics need, in the correct format.
4. A sample with the change has the same environment.

Only a run that passes all steps is a sample. The report lists each other run
with the reason.

Step 2 uses only the history of git, so it does not look at the result of a
run. For the same reason, it cannot tell that a later commit removed the
change, or that a version without the change corrects the same failure in a
different way. A person must look for this.

## The chain of reasoning

Steps 1 to 7 calculate, and each uses the result of the step before it. Step 8
is separate evidence that no count can give. Step 9 needs both.

### Step 1: Define the failure and the trigger

Write what counts as a failure, and which situation can cause it. A run
triggers when this situation occurs in it. Count only the samples that
triggered, and use the same definitions for the two groups.

Reasons:

- A run without the situation cannot fail. If it counts, a change looks good
  because nothing tested it.
- A run that stopped before the situation was over had less time to fail. If it
  counts as a run without the failure, a change that makes runs stop looks
  good. Such a run has no result, except when the failure occurred before the
  stop.

At least one run without the change must have the failure. If none has it, the
runs do not show that the failure exists, or the metric does not find it. New
runs without a failure then prove nothing, and the confidence is unknown.

Result: four counts, [N1](#n1).

### Step 2: Estimate the old failure rate

The runs without the change are a sample. The share of failures in the sample
is not the failure rate, because many different rates can give the same
counts. So the old failure rate is a distribution: it tells how probable each
possible rate is.

The next steps use the full distribution. The interval that people quote is
only a summary for the reader, and no step calculates with it.

Result: the distribution of the old rate, [N2](#n2).

### Step 3: Assume that the change does nothing

The failure rate with the change is then the old rate. For each possible rate
of step 2, calculate the probability of the new result. Then take the mean,
where a more probable rate has more weight.

Result: the probability of the new result by luck, [N3](#n3).

This is not the probability that the change does nothing. It tells how
probable the result is under the assumption, and not how probable the
assumption is after the result. Steps 4 to 6 make this change of direction.

### Step 4: Assume that the failure is fixed

No run can then fail, so a result without a failure is certain, [N4](#n4).

One failure with the change makes this assumption impossible. The confidence
in "fixed" is then zero, and only step 7 can show an improvement.

### Step 5: Compare the two assumptions

Divide the probability of step 4 by the probability of step 3.

Result: the Bayes factor, [N5](#n5). It tells how many times better "fixed"
explains the result than "does nothing". This is all that the runs can say
about these two assumptions.

### Step 6: Add the belief from before the runs

The runs tell how far to move a belief, and not where it starts. The start is
the prior: the probability that the change works, before its first run. The
report uses two priors, a neutral one and a careful one, [N6](#n6).

Result: the confidence that the failure is fixed, one value for each prior,
[N7](#n7).

- Both values are high: the runs decide the result.
- The two values are far apart: the prior decides the result, and more runs
  are necessary.

When there are enough finished changes, the share of them that worked can
replace the two priors.

### Step 7: Allow a change that helps only in part

Steps 3 to 6 know only two cases, "does nothing" and "fixed". But a change can
also make the failure less frequent. A result without a failure is then not
rare, [N8](#n8). So a high confidence in "fixed" excludes "does nothing", but
it does not fully exclude "helps in part".

For this reason, estimate the new rate also, in the same way as the old rate
in step 2, [N9](#n9).

This step also starts from a belief: before the runs with the change, each new
rate is equally probable. So the confidence in "lower" does not start in the
middle. It starts at the mean of the old rate, [N10](#n10). When the old rate
is high, it starts high, and some new runs that all fail do not make it low.

Results:

- the confidence that the new rate is lower than the old rate, [N10](#n10)
- the upper limit of the new rate, [N11](#n11). It tells how frequent the
  failure can still be.

### Step 8: Look for the cause

Steps 1 to 7 compare the versions with the change and the versions without it.
The versions with the change have other commits also. So the steps show that
the failure went away with these versions, and not why.

These facts point to the change:

- The improvement starts with the first version that has the change.
- In a re-execution of the same recorded run, the old code and the new code
  decide differently at the place of the failure.

### Step 9: Decide

There are two decisions, and the second needs more:

- **Apply the change** when the confidence in "fixed" or in "lower" is high
  enough, and no base metric, such as the share of complete runs or the run
  time, became worse.
- **Close the issue** when the confidence in "fixed" is also high for both
  priors, and one of these is true:
  - The upper limit of step 7 is at or below the failure rate that you accept.
  - Step 8 shows that the change removes the cause, so that the failure occurs
    always or never at this place. "Helps in part" is then not possible.

High confidence in "fixed" is not sufficient to close the issue. When the old
rate is high, few runs give it, and the upper limit is then still high,
[N12](#n12).

The level of confidence is not a result of the calculation. It is a choice
between two costs: accepting a change that does not work, and doing more runs
for a change that already works, [N12](#n12). When there are enough closed
issues, the share of them where the failure returned tells if the level must be
higher or can be lower.

Without step 8, say only that the failure rate is lower in the versions with
the change. Do not say that the change is the reason.

## How to read the result

"High" means at or above the agreed level, [N12](#n12).

| Runs with the change | Confidence | Meaning | Action |
|---|---|---|---|
| No failure | "Fixed" is high for both priors, and the upper limit is acceptable or step 8 shows the cause | Fixed | Apply the change and close the issue |
| No failure | "Fixed" is high for both priors only | The change has an effect, but the failure can still occur sometimes | Apply the change and keep the issue open |
| No failure | "Fixed" is high for the neutral prior only | Probably an effect, but the prior still decides | Apply the change and keep the issue open |
| No failure | "Fixed" is not high | Not sufficient evidence | Do more runs |
| Some failures | "Lower" is high | Less frequent, but not fixed, [N14](#n14) | Keep the change and the issue |
| Some failures | "Lower" is not high | No sufficient sign of an improvement | Do more runs, or examine the change again |
| None triggered, or not recorded | Unknown | No evidence for or against the change | Get runs that trigger |
| Any, but no run without the change failed | Unknown | Nothing shows that the failure exists | Examine the metric and the runs without the change |

Three errors are easy to make:

- The confidence is not the probability that the next run is successful. It is
  the probability that the claim is true, when the premises below are true.
- Do not compare a confidence with zero. Compare it with its prior, because the
  prior is the value without any run with the change. The report shows the
  prior after each value.
- A rare failure needs very many runs, [N12](#n12). For such a failure, use a
  re-execution, or count the wrong decision that is the defect, also when no
  visible failure came after it. Do not count an event that also occurs in a
  correct run, because the metric then does not find the failure itself.

## Premises

The result is only as good as these premises:

| Premise | If it is false | Check today |
|---|---|---|
| The change has an effect in each run whose version contains it, and in no other run | The two groups are mixed, and the difference looks smaller | A person looks at the versions in the report |
| The metric finds the failure itself, and not only an event that also occurs in a correct run | All steps use wrong counts | A person looks at some runs |
| The environment is the same with and without the change | The environment can be the reason | The report keeps game versions, stages, paths to the phone and platforms apart |
| A run without the necessary records is not a run without a failure | The change looks too good | Such a run is not a sample |
| A run without the failure had the full time to fail | The change looks too good when more runs with it stop early | The metric gives no result for such a run. The report counts the runs that stopped early and have a result without the failure |
| The change does not alter how frequently, or how strongly, the situation occurs | The two groups are not comparable | The caller compares `triggered` with `runs` in the report. Nothing shows how strong the situation was |
| Nobody selected the runs because of their result | The old rate is too high, and the confidence also, [N13](#n13) | The steps above select the samples, and none of them looks at the result |
| The runs are independent of each other | There is less evidence than the counts say | None |

## Example and calculation of each number

The example is the unit table error of issue #140. #140 counted each valid
run, and did not look for a trigger.

What the example permits you to say:

> With this change, the failure rate is almost certainly lower
> ([N10](#n10)). The failure is probably fixed ([N7](#n7)), but the runs do not
> exclude that it still occurs sometimes ([N11](#n11)). They do not show that
> the change is the cause.

These symbols are in the formulas:

- `k` of `n` runs without the change failed, and `x` of `m` runs with it.
- `B(a, b)` is the beta function: `(a-1)! × (b-1)! / (a+b-1)!` for whole
  numbers.
- `Beta(a, b)` is the beta distribution.

| Mark | Number | Value in the example |
|---|---|---|
| [N1](#n1) | The counts | 8 of 21, and 0 of 9 |
| [N2](#n2) | Old failure rate | mean 39%, 95% interval from 21% to 59% |
| [N3](#n3) | Probability of the result by luck | 0.0247 |
| [N4](#n4) | Probability of the result when fixed | 1 |
| [N5](#n5) | Bayes factor | 40.5 |
| [N6](#n6) | Priors | 0.5 and 0.2 |
| [N7](#n7) | Confidence that the failure is fixed | 0.976 and 0.910 |
| [N8](#n8) | Probability of the result when the rate falls to a quarter | 0.41 |
| [N9](#n9) | New failure rate | mean 9% |
| [N10](#n10) | Confidence that the failure rate is lower | 0.982, from a prior of 0.391 |
| [N11](#n11) | Upper limit of the new failure rate | 25.9% |
| [N12](#n12) | Level, the runs that it needs, and the limit then | 0.95, 7 or 11 runs, and 22.1% |
| [N13](#n13) | Confidence with a lower old rate | 0.866 |
| [N14](#n14) | Result with one failure | 0, 0.913 and 39.4% |

### N1

The counts of the runs that triggered: `k = 8`, `n = 21`, `x = 0`, `m = 9`. In
the report, they are the rows `failed` and `triggered`.

### N2

`Beta(1 + k, 1 + n - k) = Beta(9, 14)`. Before the runs, each rate is equally
probable, which is `Beta(1, 1)`. Each failure adds 1 to the first value, and
each run without a failure adds 1 to the second.

- Mean: `9 / (9 + 14) = 0.39`.
- 95% interval: the values with 2.5% of the distribution below and above them,
  0.207 and 0.593.

### N3

For one rate `p`, the probability of no failure in `m` runs is `(1 - p)^m`. The
weighted mean on the distribution of N2 is:

`B(1 + k, 1 + n - k + m) / B(1 + k, 1 + n - k) = B(9, 23) / B(9, 14) = 0.0247`

### N4

With a failure rate of 0, the probability is `(1 - 0)^9 = 1`.

### N5

`N4 / N3 = 1 / 0.02467 = 40.5`

### N6

0.5 is the neutral prior: the change works or does not work, with equal
probability. 0.2 is the careful prior: one of five such changes works. Both
are assumptions, and no count of past changes supports them yet.

### N7

`prior / (prior + (1 - prior) × N3)`

- Prior 0.5: `0.5 / (0.5 + 0.5 × 0.0247) = 0.976`
- Prior 0.2: `0.2 / (0.2 + 0.8 × 0.0247) = 0.910`

The same calculation with odds: 1 to 1 becomes 40.5 to 1, and 1 to 4 becomes
40.5 to 4. In the report: `confidence that the failure is fixed`, from
`confidence/p_fixed.sql`.

### N8

The weighted mean of `(1 - p / 4)^9` on the distribution of N2, by numerical
integration: 0.407. So "fixed" explains the result only `1 / 0.407 = 2.5` times
better than "the rate falls to a quarter". The quarter is only an example, and
the report does not have this number.

### N9

`Beta(1 + x, 1 + m - x) = Beta(1, 10)`, by the rule of N2. The mean is
`1 / 11 = 0.09`.

### N10

The probability that a rate from N9 is lower than a rate from N2. Without a new
failure, it is:

`1 - B(1 + k, 2 + n - k + m) / B(1 + k, 1 + n - k) = 1 - B(9, 24) / B(9, 14) = 0.982`

The prior, without a run with the change, is the mean of N2:
`9 / (9 + 14) = 0.391`.

An old rate near the end of the scale shows why the prior matters. With 19
failures in 20 runs, the prior is 0.909. After 3 new runs that all fail, the
value is still 0.700. This is less than the prior, so the runs speak against
the change.

`confidence/p_lower.sql` has the exact sum for all counts. In the report:
`confidence that the failure rate is lower`.

### N11

The rate that has 95% of the distribution of N9 below it. Without a new
failure, it is:

`1 - 0.05^(1 / (m + 1)) = 1 - 0.05^(1 / 10) = 0.259`

`confidence/rate_limit.sql` finds the value for all counts, in steps of
0.0001. In the report: `failure rate with the change`.

### N12

The level 0.95 is a starting choice, not a rule from math. It accepts a wrong
decision in at most one of 20 cases: the cost of accepting a change that does
not work is treated as 19 times the cost of doing more runs. This does not
include a change that helps only in part, so step 9 also needs N11 to close an
issue.

One complete run takes about one hour. The table gives the smallest `m` without
a failure for three levels, with the priors 0.5 and 0.2:

| Level | 12 of 20 | 8 of 21 | 3 of 20 |
|---|---|---|---|
| 0.90 | 3 / 5 | 5 / 9 | 15 / 29 |
| 0.95 | 4 / 6 | 7 / 11 | 22 / 38 |
| 0.99 | 7 / 9 | 12 / 17 | 42 / 68 |

From 0.90 to 0.95 cuts the allowed error rate in half for 2 more runs on 8 of
21. From 0.95 to 0.99 adds many more hours, while a returned failure in this
project only reopens the issue.

For the level 0.95, the table below also gives N11 for the larger number of
runs. Only the counts 8 of 21 are from real runs.

| Failures without the change | Runs, prior 0.5 | Runs, prior 0.2 | Upper limit then |
|---|---|---|---|
| 12 of 20 | 4 | 6 | 34.8% |
| 8 of 21 | 7 | 11 | 22.1% |
| 3 of 20 | 22 | 38 | 7.4% |
| 1 of 50 | 170 | 390 | 0.8% |

The example has 9 runs. So N7 is above the level for the prior 0.5, and below
it for the prior 0.2.

In the first row, 6 runs make "fixed" high for both priors, but the failure
can still occur in one of three runs. So step 9 asks for more than N7.

### N13

N7 for the prior 0.5 with `k = 4` and not 8: 0.866 and not 0.976. The new runs
are the same. So an old rate that is too high gives too much confidence.

### N14

The example with `x = 1` and not 0:

- N7 is 0, because "fixed" permits no failure.
- N10 is 0.913.
- N11 is 39.4%.
