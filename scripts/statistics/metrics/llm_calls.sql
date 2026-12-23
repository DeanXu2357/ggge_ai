-- needs: text read, llm answer
create view llm_calls as
select run,
       count(*) filter (event = 'text read') as llm_text_calls,
       count(*) filter (event = 'llm answer') as llm_screen_calls
from events
group by run;
