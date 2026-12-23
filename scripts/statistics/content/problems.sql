-- needs: stage.level
create view problems as
select run,
       count(*) filter (level in ('ERROR', 'CRITICAL')) + if(any_value(crash) is null, 0, 1)
           as errors,
       count(*) filter (level = 'WARNING') as warnings
from runs
left join events using (run)
group by run;
