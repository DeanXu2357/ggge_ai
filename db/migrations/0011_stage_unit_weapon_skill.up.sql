-- The '武裝、技能' list of each unit, as JSON arrays in list order. NULL is a list that the
-- survey did not read. The shape of each item follows 'StageWeapon' and 'StageSkill' in
-- src/ggge_ai_2/stagedata/contract.py; the next stage models the items.
ALTER TABLE stage_unit
    ADD COLUMN weapons jsonb CHECK (weapons IS NULL OR jsonb_typeof(weapons) = 'array'),
    ADD COLUMN mech_skills jsonb CHECK (mech_skills IS NULL OR jsonb_typeof(mech_skills) = 'array'),
    ADD COLUMN pilot_skills jsonb CHECK (pilot_skills IS NULL OR jsonb_typeof(pilot_skills) = 'array');
