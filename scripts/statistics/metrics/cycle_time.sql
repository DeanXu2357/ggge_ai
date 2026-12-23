-- needs: cycle.time
create view cycle_time as
select run,
       count(*) filter (event = 'cycle') as cycles,
       median(seconds) as cycle_median_s,
       quantile_cont(seconds, 0.95) as cycle_p95_s
from (
    select run, event,
           cycle_at - lag(cycle_at) over (partition by run, event order by cycle_at) as seconds
    from events
)
group by run;
