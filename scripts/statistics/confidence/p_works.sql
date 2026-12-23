create macro log_beta(a, b) as lgamma(a) + lgamma(b) - lgamma(a + b);

-- The method of issue #140. A change that works never fails. A change that does not work
-- fails at the rate of the runs without it, which is a Beta distribution on a flat prior.
create macro p_works(prior, old_failed, old_runs, new_failed, new_runs) as
if(new_failed > 0, 0,
   prior / (prior + (1 - prior) * exp(
       log_beta(1 + old_failed, 1 + old_runs - old_failed + new_runs)
       - log_beta(1 + old_failed, 1 + old_runs - old_failed)
   )));
