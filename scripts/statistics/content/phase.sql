-- needs: act.step?, wait.step, terrain survey, survey result.missing
-- spans: map_sync.decide[map_sync.phase]?
create view phase as
select phases.run,
       case
           when result_at is not null then 'result'
           when text_at is not null then 'text'
           when visit_at is not null then 'map sync: harvest'
           when map_phase is not null then 'map sync: ' || map_phase
           when explore_at is not null then 'map sync: explore'
           else 'entry'
       end as phase,
       phase in ('result', 'text', 'map sync: harvest') as map_finished,
       phase in ('result', 'text') as harvested,
       unit_detail_minutes,
       (coalesce(result_at, stopped_at) - text_at) / 60 as text_minutes,
       (survey.record->>'missing')::bigint as missing
from phases
left join map_sync_times using (run)
left join events as survey on survey.run = phases.run and survey.event = 'survey result';
