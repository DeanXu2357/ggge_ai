ALTER TABLE stage_unit
    DROP COLUMN terrain_adaptability_space,
    DROP COLUMN terrain_adaptability_atmospheric,
    DROP COLUMN terrain_adaptability_ground,
    DROP COLUMN terrain_adaptability_surface,
    DROP COLUMN terrain_adaptability_underwater;
ALTER TABLE stage_terrain
    DROP COLUMN source;
