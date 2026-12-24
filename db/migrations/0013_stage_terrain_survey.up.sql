-- 'box' is the whole terrain box of an empty cell. 'unit' is the one terrain that the blue
-- frame shows for the unit on the cell, so the cell can have more terrains. The code that
-- wrote the rows before this step had no 'unit' terrain.
ALTER TABLE stage_terrain
    ADD COLUMN source text NOT NULL DEFAULT 'box' CHECK (source IN ('box', 'unit'));
ALTER TABLE stage_terrain
    ALTER COLUMN source DROP DEFAULT;

-- The grades of '地形適性': 3 is ○, 2 is △ and 1 is －, as 'unit_terrain.grade'. NULL is a
-- grade that the survey did not read.
ALTER TABLE stage_unit
    ADD COLUMN terrain_adaptability_space integer
        CHECK (terrain_adaptability_space BETWEEN 1 AND 3),
    ADD COLUMN terrain_adaptability_atmospheric integer
        CHECK (terrain_adaptability_atmospheric BETWEEN 1 AND 3),
    ADD COLUMN terrain_adaptability_ground integer
        CHECK (terrain_adaptability_ground BETWEEN 1 AND 3),
    ADD COLUMN terrain_adaptability_surface integer
        CHECK (terrain_adaptability_surface BETWEEN 1 AND 3),
    ADD COLUMN terrain_adaptability_underwater integer
        CHECK (terrain_adaptability_underwater BETWEEN 1 AND 3);
