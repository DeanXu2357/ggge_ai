-- needs: terrain survey.read
-- spans: map_sync.decide[map_sync.terrain_cells]?
create view terrain as
with progress as (
    select run, max(attributes['map_sync.terrain_cells']::bigint) as cells
    from spans
    where name = 'map_sync.decide'
    group by run
)
select runs.run,
       -- A run that stopped in the harvest has no total. The planner then tells what it read
       -- until then, without the cells under the units.
       coalesce(any_value((record->>'read')::bigint), any_value(cells)) as terrain_cells
from runs
left join progress using (run)
left join events on events.run = runs.run and event = 'terrain survey'
group by runs.run;
