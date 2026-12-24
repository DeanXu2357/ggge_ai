-- One row for each step of the agent. The planner writes a span for each of its decisions, with
-- its phase. A step without that span, such as the last step of a run that stopped, is in the
-- phase of the step before it. No step has a phase in a run from before the attribute.
create table steps as
select events.run, step, logged_at,
       lead(logged_at) over (partition by events.run order by logged_at) as next_at,
       last_value(spans.attributes['map_sync.phase'] ignore nulls) over (
           partition by events.run order by logged_at
       ) as map_phase
from events
left join spans
    on spans.run = events.run
    and spans.trace_id = events.trace_id
    and spans.name = 'map_sync.decide'
where event in ('act', 'wait');

-- The time when each run reached each phase, or null when it did not reach it.
create table phases as
with marks as (
    select run,
           min(logged_at) filter (event in ('act', 'wait') and starts_with(step, 'map_sync_'))
               as explore_at,
           -- Only the harvest opens a unit, so a visit shows that the map was finished.
           min(logged_at) filter (event = 'act' and ends_with(step, '_panel_tap')) as visit_at,
           min(logged_at) filter (event = 'terrain survey') as text_at,
           min(logged_at) filter (event = 'survey result') as result_at,
           max(logged_at) as stopped_at
    from events
    group by run
),
last_steps as (
    select run, arg_max(map_phase, logged_at) as map_phase
    from steps
    group by run
)
select * from marks left join last_steps using (run);

-- The minutes of each phase of the map sync. The harvest reads the terrain and the units by
-- turns, so its parts are sums of steps. A camera move can go to a cell or to a unit, and the
-- step does not tell which, so the moves are a part of their own.
create table map_sync_times as
with parts as (
    select run, steps.map_phase, visit_at,
           case
               when step = 'map_sync_tap_empty' then 'terrain'
               when step in ('map_sync_tap_enemy', 'map_sync_tap_ally') then 'unit'
               when starts_with(step, 'map_sync_') then 'move'
               else 'unit'
           end as part,
           least(next_at, text_at, stopped_at) as until_at,
           greatest(until_at - logged_at, 0) / 60 as minutes,
           -- A run without a phase in its spans has the visits only, so the time of the units
           -- starts with the first visit in each run.
           greatest(until_at - greatest(logged_at, visit_at), 0) / 60 as visit_minutes
    from steps
    join phases using (run)
)
select run,
       sum(minutes) filter (map_phase = 'explore') as explore_minutes,
       if(bool_or(map_phase <> 'explore'),
          coalesce(sum(minutes) filter (map_phase = 'confirm units'), 0), null)
           as confirm_minutes,
       if(bool_or(map_phase = 'harvest'),
          coalesce(sum(minutes) filter (map_phase = 'harvest' and part = 'terrain'), 0), null)
           as terrain_minutes,
       if(bool_or(map_phase = 'harvest'),
          coalesce(sum(minutes) filter (map_phase = 'harvest' and part = 'move'), 0), null)
           as harvest_move_minutes,
       sum(visit_minutes) filter (part = 'unit' and visit_at is not null) as unit_detail_minutes
from parts
group by run;
