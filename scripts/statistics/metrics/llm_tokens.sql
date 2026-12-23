-- optional: a local model writes no tokens, and its run is still a sample
-- spans: anthropic.messages.create[gen_ai.usage.input_tokens],
--   anthropic.messages.create[gen_ai.usage.cache_read.input_tokens],
--   anthropic.messages.create[gen_ai.usage.output_tokens]
create view llm_tokens as
with usage as (
    select run,
           attributes['gen_ai.usage.input_tokens']::bigint as input,
           attributes['gen_ai.usage.cache_read.input_tokens']::bigint as cached,
           attributes['gen_ai.usage.output_tokens']::bigint as output
    from spans
    where name = 'anthropic.messages.create'
)
select run,
       coalesce(sum(input), 0)::bigint as llm_input_tokens,
       coalesce(sum(cached), 0)::bigint as llm_cached_tokens,
       coalesce(sum(output), 0)::bigint as llm_output_tokens
from runs
left join usage using (run)
group by run;
