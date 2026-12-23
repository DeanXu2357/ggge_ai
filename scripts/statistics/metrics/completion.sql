-- needs: survey result
create view completion as
select run, bool_or(event = 'survey result') as completed
from events
group by run;
