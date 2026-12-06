-- Warning: this step fails when one app version of a stage has the data of two runs. It
-- deletes no data. Decide which run to keep and delete the other runs first.
ALTER TABLE stage_terrain DROP CONSTRAINT stage_terrain_stage_fkey;
ALTER TABLE stage_deploy_cell DROP CONSTRAINT stage_deploy_cell_stage_fkey;
ALTER TABLE stage_unit DROP CONSTRAINT stage_unit_stage_fkey;

ALTER TABLE stage
    DROP CONSTRAINT stage_surveyed_at_check,
    DROP CONSTRAINT stage_pkey,
    DROP COLUMN run_id,
    DROP COLUMN surveyed_at,
    ADD PRIMARY KEY (id, app_version);

ALTER TABLE stage_terrain
    DROP CONSTRAINT stage_terrain_pkey,
    DROP COLUMN stage_run_id,
    ADD PRIMARY KEY (stage_id, stage_app_version, cell_column, cell_row, terrain),
    ADD CONSTRAINT stage_terrain_stage_id_stage_app_version_fkey
        FOREIGN KEY (stage_id, stage_app_version)
        REFERENCES stage (id, app_version) ON DELETE CASCADE;

ALTER TABLE stage_deploy_cell
    DROP CONSTRAINT stage_deploy_cell_pkey,
    DROP CONSTRAINT stage_deploy_cell_cell_key,
    DROP COLUMN stage_run_id,
    ADD PRIMARY KEY (stage_id, stage_app_version, slot),
    ADD CONSTRAINT stage_deploy_cell_stage_id_stage_app_version_cell_column_ce_key
        UNIQUE (stage_id, stage_app_version, cell_column, cell_row),
    ADD CONSTRAINT stage_deploy_cell_stage_id_stage_app_version_fkey
        FOREIGN KEY (stage_id, stage_app_version)
        REFERENCES stage (id, app_version) ON DELETE CASCADE;

ALTER TABLE stage_unit
    DROP CONSTRAINT stage_unit_pkey,
    DROP COLUMN stage_run_id,
    ADD PRIMARY KEY (stage_id, stage_app_version, sort),
    ADD CONSTRAINT stage_unit_stage_id_stage_app_version_fkey
        FOREIGN KEY (stage_id, stage_app_version)
        REFERENCES stage (id, app_version) ON DELETE CASCADE;
