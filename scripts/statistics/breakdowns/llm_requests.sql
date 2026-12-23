-- spans: llm[llm.caller], llm[llm.model], llm[gen_ai.provider.name]?,
--   text_read[text.op]?, text_read[text.kind]?,
--   anthropic.messages.create[gen_ai.provider.name]?,
--   anthropic.messages.create[gen_ai.usage.input_tokens]?,
--   anthropic.messages.create[gen_ai.usage.cache_read.input_tokens]?,
--   anthropic.messages.create[gen_ai.usage.output_tokens]?
create view llm_requests as
with requests as (
    select llm.run,
           coalesce(
               nullif(concat_ws(' ', asked.attributes['text.op'], asked.attributes['text.kind']), ''),
               llm.attributes['llm.caller']
           ) as purpose,
           coalesce(
               sdk.attributes['gen_ai.provider.name'],
               llm.attributes['gen_ai.provider.name'],
               'unknown'
           ) as provider,
           llm.attributes['llm.model'] as model,
           llm.seconds,
           sdk.attributes['gen_ai.usage.input_tokens']::bigint as input,
           sdk.attributes['gen_ai.usage.cache_read.input_tokens']::bigint as cached,
           sdk.attributes['gen_ai.usage.output_tokens']::bigint as output
    from spans as llm
    left join spans as asked
        on asked.run = llm.run and asked.span_id = llm.parent_id and asked.name = 'text_read'
    left join spans as sdk
        on sdk.run = llm.run and sdk.parent_id = llm.span_id
        and sdk.name = 'anthropic.messages.create'
    where llm.name = 'llm'
)
select run, purpose, provider, model,
       count(*) as calls,
       sum(seconds) / 60 as minutes,
       median(seconds) as median_s,
       quantile_cont(seconds, 0.95) as p95_s,
       sum(input)::bigint as input_tokens,
       sum(cached)::bigint as cached_tokens,
       sum(output)::bigint as output_tokens
from requests
group by run, purpose, provider, model;
