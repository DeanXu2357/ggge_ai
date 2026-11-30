# Drafted cases

Claude drafted these rows from the frames. The user has not ruled them. No test reads this
directory. After the user approves a row, its new keys go into the row with the same `id` in
`data/labeled/cases.jsonl`, and this directory goes away. The frames are already in
`data/labeled/frames/`, and `file` names each one.

- `terrain_adaptability`: the row '地形適性' of the summary page.
  - `grades`: the symbol of each terrain. ○ is 3, △ is 2, and － is 1.
  - `current`: the terrain inside the blue frame, where the unit is now.
- `faction_label`: the text of the colored label under '移動力'. Only '我軍' and '敵軍' have
  a frame.
