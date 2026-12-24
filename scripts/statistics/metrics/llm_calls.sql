-- needs: text read, llm answer
-- spans: llm
create view llm_calls as
with calls as (
    select run, seconds from spans where name = 'llm'
),
usable as (
    select run, count(*) as answers
    from events
    where event in ('text read', 'llm answer')
    group by run
)
select run,
       count(seconds) as llm_calls,
       count(seconds) - coalesce(any_value(answers), 0) as llm_unusable,
       coalesce(sum(seconds), 0) / 60 as llm_minutes
from runs
left join calls using (run)
left join usable using (run)
group by run;
