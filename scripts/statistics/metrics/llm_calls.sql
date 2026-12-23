-- needs: text read, llm answer
-- spans: llm[llm.caller]
create view llm_calls as
with calls as (
    select run, seconds, attributes['llm.caller'] as caller from spans where name = 'llm'
),
usable as (
    select run, count(*) as answers
    from events
    where event in ('text read', 'llm answer')
    group by run
)
select run,
       count(*) filter (caller = 'text_reader') as llm_text_calls,
       count(*) filter (caller = 'interpreter') as llm_screen_calls,
       count(seconds) - coalesce(any_value(answers), 0) as llm_unusable,
       coalesce(sum(seconds), 0) / 60 as llm_minutes,
       median(seconds) filter (caller = 'text_reader') as llm_text_median_s,
       quantile_cont(seconds, 0.95) filter (caller = 'text_reader') as llm_text_p95_s,
       median(seconds) filter (caller = 'interpreter') as llm_screen_median_s,
       quantile_cont(seconds, 0.95) filter (caller = 'interpreter') as llm_screen_p95_s
from runs
left join calls using (run)
left join usable using (run)
group by run;
