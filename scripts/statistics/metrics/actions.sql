-- needs: act.gesture
create view actions as
select run,
       count(*) filter (event = 'act') as steps,
       count(*) filter (event = 'act' and gesture like 'Swipe%') as swipes
from events
group by run;
