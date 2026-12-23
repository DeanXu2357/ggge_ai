-- needs: act.step, weapon skill list.anchor, weapon skill list.weapons,
--   weapon skill list.pilot_skills, weapon skill list.mech_skills, ability list.anchor,
--   ability list.pilot_abilities, ability list.mech_abilities
create view units as
with visits as (
    select run, logged_at, step as opened_by
    from events
    where event = 'act' and ends_with(step, '_panel_tap')
),
lists as (
    select run, event, record, opened_by
    from events
    asof left join visits using (run, logged_at)
    where event in ('weapon skill list', 'ability list')
    -- A later visit of a unit replaces the visit before it.
    qualify row_number() over (
        partition by run, event, record->>'anchor' order by logged_at desc
    ) = 1
)
select run,
       count(*) filter (
           event = 'weapon skill list' and opened_by = 'player_phase_overview__enemy_panel_tap'
       ) as enemy_units,
       count(*) filter (
           event = 'weapon skill list' and opened_by = 'select_action_in_battle__ally_panel_tap'
       ) as our_units,
       count(*) filter (
           event = 'weapon skill list' and opened_by = 'player_phase_overview__ally_panel_tap'
       ) as npc_allies,
       coalesce(sum((record->>'weapons')::bigint), 0)::bigint as weapons,
       coalesce(sum((record->>'pilot_skills')::bigint), 0)::bigint as pilot_skills,
       coalesce(sum((record->>'mech_skills')::bigint), 0)::bigint as mech_skills,
       coalesce(sum((record->>'pilot_abilities')::bigint), 0)::bigint as pilot_abilities,
       coalesce(sum((record->>'mech_abilities')::bigint), 0)::bigint as mech_abilities
from runs
left join lists using (run)
group by run;
