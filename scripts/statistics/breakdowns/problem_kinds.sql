-- runs: all
-- needs: stage.level
create view problem_kinds as
select run, if(level = 'WARNING', level, 'ERROR') as level, event as problem, count(*) as count
from events
where level in ('WARNING', 'ERROR', 'CRITICAL')
group by all
union all
select run, 'ERROR', 'crash: ' || crash, 1
from runs
where crash is not null;
