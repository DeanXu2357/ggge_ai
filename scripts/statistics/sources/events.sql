create table events as
select regexp_extract(filename, '([^/]+)/run\.log$', 1) as run,
       if(is_cycle, 'cycle', record->>'message') as event,
       -- Warning: a cycle record has the monotonic clock of the host in 'time'. Each other
       -- record has the epoch. Do not compare the two columns.
       if(is_cycle, null, (record->>'time')::double) as logged_at,
       if(is_cycle, (record->>'time')::double, null) as cycle_at,
       record->>'level' as level,
       record->>'step' as step,
       record->>'gesture' as gesture,
       record->>'trace_id' as trace_id,
       -- 'belief' and 'readings' are nine tenths of the logs, and no metric reads them.
       if(record->>'message' = 'plan input',
          json_merge_patch(record, '{"belief": null, "readings": null}'), record) as record
from (
    select json as record,
           filename,
           json->>'logger' = 'ggge_ai_2.agent.loop.cycle' as is_cycle
    from read_ndjson_objects(getvariable('logs'), filename = true, maximum_object_size = 50000000)
);
