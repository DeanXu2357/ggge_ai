create table survey_results as
select regexp_extract(filename, '([^/]+)/survey_result\.json$', 1) as run,
       try_cast(content as json) as result
from read_text(getvariable('result_files'));
