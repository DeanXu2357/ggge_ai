-- The limit that the failure rate is below with a probability of 95%, in steps of 0.0001. The
-- rate is Beta(1 + failed, 1 + runs - failed). It is below a value with the probability that
-- 'runs' + 1 tries at that value give more than 'failed' failures.
create macro rate_limit(failed, runs) as
coalesce(list_min(list_filter(
    list_transform(range(1, 10000), lambda i: i / 10000),
    lambda rate: list_sum(list_transform(
        range(0, 1 + failed),
        lambda j: exp(
            lgamma(runs + 2) - lgamma(j + 1) - lgamma(runs + 2 - j)
            + j * ln(rate) + (runs + 1 - j) * ln(1 - rate)
        )
    )) <= 0.05
)), 1);
