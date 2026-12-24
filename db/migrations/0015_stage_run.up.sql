-- Each survey run keeps its own data of a stage. The rows before this step have no run, so
-- they get the run 'legacy'. Their 'surveyed_at' stays NULL, which is older than each run.
ALTER TABLE stage_terrain DROP CONSTRAINT stage_terrain_stage_id_stage_app_version_fkey;
ALTER TABLE stage_deploy_cell DROP CONSTRAINT stage_deploy_cell_stage_id_stage_app_version_fkey;
ALTER TABLE stage_unit DROP CONSTRAINT stage_unit_stage_id_stage_app_version_fkey;

ALTER TABLE stage
    ADD COLUMN run_id text NOT NULL DEFAULT 'legacy',
    ADD COLUMN surveyed_at timestamptz,
    DROP CONSTRAINT stage_pkey,
    ADD PRIMARY KEY (id, app_version, run_id),
    ADD CONSTRAINT stage_surveyed_at_check CHECK (run_id = 'legacy' OR surveyed_at IS NOT NULL);
ALTER TABLE stage ALTER COLUMN run_id DROP DEFAULT;

ALTER TABLE stage_terrain
    ADD COLUMN stage_run_id text NOT NULL DEFAULT 'legacy',
    DROP CONSTRAINT stage_terrain_pkey,
    ADD PRIMARY KEY
        (stage_id, stage_app_version, stage_run_id, cell_column, cell_row, terrain),
    ADD CONSTRAINT stage_terrain_stage_fkey
        FOREIGN KEY (stage_id, stage_app_version, stage_run_id)
        REFERENCES stage (id, app_version, run_id) ON DELETE CASCADE;
ALTER TABLE stage_terrain ALTER COLUMN stage_run_id DROP DEFAULT;

ALTER TABLE stage_deploy_cell
    ADD COLUMN stage_run_id text NOT NULL DEFAULT 'legacy',
    DROP CONSTRAINT stage_deploy_cell_pkey,
    DROP CONSTRAINT stage_deploy_cell_stage_id_stage_app_version_cell_column_ce_key,
    ADD PRIMARY KEY (stage_id, stage_app_version, stage_run_id, slot),
    ADD CONSTRAINT stage_deploy_cell_cell_key
        UNIQUE (stage_id, stage_app_version, stage_run_id, cell_column, cell_row),
    ADD CONSTRAINT stage_deploy_cell_stage_fkey
        FOREIGN KEY (stage_id, stage_app_version, stage_run_id)
        REFERENCES stage (id, app_version, run_id) ON DELETE CASCADE;
ALTER TABLE stage_deploy_cell ALTER COLUMN stage_run_id DROP DEFAULT;

ALTER TABLE stage_unit
    ADD COLUMN stage_run_id text NOT NULL DEFAULT 'legacy',
    DROP CONSTRAINT stage_unit_pkey,
    ADD PRIMARY KEY (stage_id, stage_app_version, stage_run_id, sort),
    ADD CONSTRAINT stage_unit_stage_fkey
        FOREIGN KEY (stage_id, stage_app_version, stage_run_id)
        REFERENCES stage (id, app_version, run_id) ON DELETE CASCADE;
ALTER TABLE stage_unit ALTER COLUMN stage_run_id DROP DEFAULT;
