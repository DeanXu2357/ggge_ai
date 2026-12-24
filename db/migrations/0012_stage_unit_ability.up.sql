-- The '能力、OP' list and the '裝置一覽' list of each unit, as JSON arrays in list order. NULL
-- is a list that the survey did not read. The shape of each item follows 'StageAbility' and
-- 'StageTextItem' in src/ggge_ai_2/stagedata/contract.py; the next stage models the items.
ALTER TABLE stage_unit
    ADD COLUMN mech_abilities jsonb CHECK (mech_abilities IS NULL OR jsonb_typeof(mech_abilities) = 'array'),
    ADD COLUMN pilot_abilities jsonb CHECK (pilot_abilities IS NULL OR jsonb_typeof(pilot_abilities) = 'array'),
    ADD COLUMN optional_parts jsonb CHECK (optional_parts IS NULL OR jsonb_typeof(optional_parts) = 'array'),
    ADD COLUMN mech_properties jsonb CHECK (mech_properties IS NULL OR jsonb_typeof(mech_properties) = 'array');
