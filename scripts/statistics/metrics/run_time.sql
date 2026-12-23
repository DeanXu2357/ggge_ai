-- needs: stage.time
create view run_time as
select run, (max(logged_at) - min(logged_at)) / 60 as run_minutes
from events
group by run;
