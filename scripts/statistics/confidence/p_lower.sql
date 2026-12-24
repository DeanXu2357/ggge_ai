-- The probability that the failure rate with the change is lower than without it. Each rate is a
-- Beta distribution on a flat prior. The sum is exact, because the counts are whole numbers.
create macro p_lower(old_failed, old_runs, new_failed, new_runs) as
list_sum(list_transform(
    range(0, 1 + old_failed),
    lambda i: exp(
        log_beta(1 + new_failed + i, 2 + new_runs - new_failed + old_runs - old_failed)
        - ln(1 + old_runs - old_failed + i)
        - log_beta(1 + i, 1 + old_runs - old_failed)
        - log_beta(1 + new_failed, 1 + new_runs - new_failed)
    )
));
