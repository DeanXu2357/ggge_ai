# Battle input data

> Type: spec—authoritative for the implementation; drift is a bug

This document maps each field of the 'load' state of
docs/spec/battle-engine-protocol.md to the data of one stage survey.
The survey does not write the 'load' payload. A converter of a later
stage writes it.

The code of the check is 'unit_gaps' of
src/ggge_ai_2/planner/unit_gaps.py, for the values on the screen, and
'missing_data' of src/ggge_ai_2/agent/survey_check.py, for all data.

## Terms of the tables

- Stage data: 'StageData' of src/ggge_ai_2/stagedata/contract.py.
- Sortie snapshot: our units in 'survey_result.json' of the run. Each
  of our units has the same detail as a unit of the stage data.
  PostgreSQL does not hold our units.
- Unit: one unit of the stage data or of the sortie snapshot.
- Required: the completeness check reports the source when the
  survey did not read it. A value that the game does not have is
  complete, for example a unit with no skill.
- Raw text: the text that the text reader read from a crop. The
  converter must derive the field from it.

## The state

| Field | Source | Required |
|---|---|---|
| units | The units of the stage data, then our units of the sortie snapshot | yes |
| phase | Fixed: 'ally' | no |
| turn | Fixed: 1 | no |
| bounds | 'columns' and 'rows' | yes |
| terrain, terrain_cells | 'terrain'. A cell of the survey can have more than one terrain. The wire has one for each cell | yes |
| pending_events, fired_events | Fixed: empty. The events are a known gap | no |

The fixed values are correct only when the survey starts at turn 1 in
the ally phase and no unit has acted.

## The unit

| Field | Source | Required |
|---|---|---|
| faction | 'faction' of a unit of the stage data. Our units: 'ally', only when the label on the summary page is '我軍' | yes |
| pos, size | 'pos' and 'size' | yes |
| hp, en | 'hp' and 'en' of 'mech_condition' | yes |
| sp, mp | 'sp' and 'mp' of 'pilot_condition' | yes |
| move_range | 'movement' of 'mech_condition' | yes |
| acted | Fixed: false | no |
| chance_steps | 'chance_step' of 'pilot_condition' | yes |
| support_attack_charges | 'support_attack' of 'pilot_condition' | yes |
| support_defend_charges | 'support_defense' of 'pilot_condition' | yes |
| skills | Raw text of 'mech_skills' and 'pilot_skills', and 'sp' of each pilot skill. The active skill of the support crew is a known gap | yes |
| map_weapon_ammo | 'ammo' of each map weapon in 'weapons'. This is the maximum, because no unit has acted | yes |
| debuffs | Raw data of the '修正效果' section. The survey can tell '無' from an effect, but it has no reader for an effect. So a unit with an effect makes the data incomplete | yes |
| has_shield | Raw text of 'mech_properties' | yes |
| support_defend_when_attack | Raw text of 'pilot_abilities' | yes |

Hypothesis: a modifier effect at the start of a stage can be something
other than a debuff. No sample shows its content. The converter
decides its form when a sample exists.

## The mech

| Field | Source | Required |
|---|---|---|
| hp, en, attack, defense, mobility, move_range | 'total' and 'bonus' of the same value in 'mech_parameters' ('movement' for 'move_range'). The survey keeps both numbers and does no arithmetic | yes |
| weapons, map_weapons | 'weapons'. A map weapon is a weapon whose 'range' is the word 'MAP' | yes |
| tags | Text of the mech tags of '組合資訊'. The wire has datamine ids, so the converter needs a table of names | yes |
| type | 'mech_role' of the panel: attack is 1, endurance is 2, support is 3 and no role is 0. For our units, the panel of the command menu | yes |
| abilities | Raw text and chips of 'mech_abilities' and 'optional_parts' | yes |

## The pilot

| Field | Source | Required |
|---|---|---|
| ranged, melee, awaken, defense, reaction, sp | 'total' and 'bonus' of the same value in 'pilot_parameters' | yes |
| tags | Text of the pilot tags of '組合資訊' | yes |
| abilities | Raw text and chips of 'pilot_abilities' | yes |

## The weapon

| Field | Source | Required |
|---|---|---|
| name | Raw text 'name' | yes |
| power, en_cost, accuracy | 'power', 'en' and 'hit' | yes |
| range_min, range_max | 'range' of a direct weapon | yes |
| apply_shape, effect_shape | 'grid' of a map weapon | yes |
| ammo_max | 'ammo' of a map weapon | yes |
| affects | 'target' of a map weapon | yes |
| categories | 'categories' | yes |
| usable_after_move | Raw text of 'effect' and 'limit' | yes |
| debuff_kind, debuff_magnitude | Raw text of 'effect' | yes |

The survey also keeps 'critical', 'damage_types' and 'core' of a
weapon. The wire has no field for them.

## Data with no field on the wire

The survey keeps these data for the later models of the engine:

- The terrain adaptability of each mech.
- The full names of the mech and of the pilot.
- The role and the state of the pilot of each of our units, from the
  panel.
- The series of the mech and of the pilot: the text of the logo, and
  its Chinese form from the text reader. The user corrects the
  Chinese form later.
- The applied-bonus mark of each tag: the green background with the
  up arrow. docs/reference/battle-prep-ui.md gives its meaning.

These data are required too.

## Known gaps

The survey does not read these data. The completeness check does not
report them. A complete survey does not make a simulation exact.

- The victory conditions, the stage events and the reinforcements.
- The support crew of each squad, its active skill, and the source and
  the number of its passive effect. Hypothesis: 'bonus' of our units
  includes the passive effect. Then 'total' minus 'bonus' removes it,
  and 'total' counts the abilities two times when the engine applies
  them again.
- The squad of each unit.
- The limit break, 'mech_sp' and 'mech_ssp' of each of our mechs.
- The datamine ids of the names and of the tags, and the checked
  Chinese names of the series.
- The order of the sortie slots, so 'deploy_cells' stays empty. 'load'
  does not use it.
