-- result: stage.terrain
create view terrain_kinds as
with cells as (
    select run, unnest(from_json(result->'$.stage.terrain', '["JSON"]')) as cell
    from survey_results
)
select run,
       array_to_string(list_sort(from_json(cell->'$[1].terrains', '["VARCHAR"]')), ' + ') as terrain,
       count(*) as cells
from cells
group by all;
