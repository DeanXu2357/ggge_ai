-- The '組合資訊' tab and the full names of each unit, as JSON objects. NULL is a tab or a page
-- that the survey did not read. The shapes follow 'StageCombination' and 'StageNames' in
-- src/ggge_ai_2/stagedata/contract.py.
ALTER TABLE stage_unit
    ADD COLUMN combination jsonb
        CHECK (combination IS NULL OR jsonb_typeof(combination) = 'object'),
    ADD COLUMN names jsonb CHECK (names IS NULL OR jsonb_typeof(names) = 'object');
