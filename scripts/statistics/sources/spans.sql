create table spans as
select regexp_extract(filename, '([^/]+)/spans\.jsonl$', 1) as run,
       span->>'name' as name,
       span->>'traceId' as trace_id,
       span->>'spanId' as span_id,
       span->>'parentSpanId' as parent_id,
       (coalesce((span->>'endTimeUnixNano')::hugeint, 0)
        - coalesce((span->>'startTimeUnixNano')::hugeint, 0)) / 1e9 as seconds,
       map_from_entries(list_transform(
           coalesce(from_json(span->'$.attributes', '["JSON"]'), []),
           lambda a: struct_pack(k := a->>'key', v := (a->>'$.value.*')[1])
       )) as attributes
from (
    select filename,
           unnest(from_json(json->'$.resourceSpans[*].scopeSpans[*].spans[*]', '["JSON"]')) as span
    from read_ndjson_objects(
        getvariable('span_files'), filename = true, maximum_object_size = 100000000
    )
);
