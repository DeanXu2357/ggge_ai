create macro log_beta(a, b) as lgamma(a) + lgamma(b) - lgamma(a + b);

-- The probability that the failure does not occur again, by the method of issue #140. It knows
-- two cases only: the failure is gone, or the rate is the rate of the runs without the change.
-- That rate is a Beta distribution on a flat prior.
create macro p_fixed(prior, old_failed, old_runs, new_failed, new_runs) as
if(new_failed > 0, 0,
   prior / (prior + (1 - prior) * exp(
       log_beta(1 + old_failed, 1 + old_runs - old_failed + new_runs)
       - log_beta(1 + old_failed, 1 + old_runs - old_failed)
   )));
