-- needs: act.step, wait.step
-- spans: map_sync.decide[map_sync.phase]
create view map_sync as
select run, explore_minutes, confirm_minutes, terrain_minutes, harvest_move_minutes
from runs
left join map_sync_times using (run);
