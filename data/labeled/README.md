# Labeled frames

This directory is the dataset of screen labels that the user ruled. The
OpenCV interpreter tests read these cases.

This directory is the authoritative copy. No script makes it again. To
change the dataset, edit the files here: add or remove a frame in
`frames/` and its row in `cases.jsonl`.

## Contents

- Only cases that the user ruled are in the dataset.
- The dataset keeps no duplicate cases. A second case of the same screen
  stays only when it is different from the first case.
- A case with `transition` true is on an animation screen (kind
  `animation` or `loading` in `assets/ui_stages/stages.json`), or on the
  unit detail tabs while a tab change still blurs or fades the content.

## Source

The first version (2026-10-26) comes from the frames of the recording
`data/ui_recordings/20261014-234132` that the user reviewed. Later cases
come from device runs in `data/runs/` and from device screenshots in
`data/map_samples/` and `data/datasets/`. The sources are not in git.
`source`, `index` and `sha256` in each row point back to the source frame.

## Files

- `frames/`: the full frames, 2340x1080. Recording frames are JPG with the
  recording file name. Run frames are PNG, named `run<run>_<index>.png`. Screenshots are PNG,
  named `map<day>_<index>.png`. The screenshots of the '武裝、技能' tab of our
  'V2突擊暴風鋼彈 (EX)' are PNG, named `v2tab<day>_<name>.png`. The screenshots of
  the '能力、OP' tab and of '裝置一覽' of the same unit are PNG, named
  `v2ab<day>_<name>.png`. Frames of a screen recording are JPG, named
  `vid<segment>_<index>.jpg`.
- `cases.jsonl`: one row for each frame, sorted by `source`, then `index`.
- `texts.jsonl`: the text of each crop that the text reader reads, for
  `scripts/benchmark_text_reader.py`: `crop` (the case ID and the crop name),
  `kind` (`name`, `text` or `chip`) and `lines`. The script cuts each crop from the
  frame of its case with the OpenCV parser. The crop names of the '能力、OP' tab
  and of '裝置一覽' are `title<n>` (the name line without the level), `panel<n>`
  (the lines of a panel without its chip), `panel<n>/chip` (two lines: the kind
  word, then the text), `row<n>/name` and `row<n>/description`. `<n>` is the
  index in the reading of the frame. Each element has one crop, from one frame
  that shows it whole. The lines use half-width `%`, `+` and `()`, except where
  the frame shows full-width parentheses.

## Fields of `cases.jsonl`

- `id`: the case ID, `rec20261014-<index>`, `run<run>-<index>`,
  `map<day>-<index>`, `v2tab<day>-<name>`, `v2ab<day>-<name>` or
  `vid<segment>-<index>`.
- `source`: the recording directory, the run directory or the screenshot
  directory.
- `index`: the frame index in the recording, the frame sequence number
  of the run, or the number in the file name of the screenshot. The file
  names in `data/datasets/` have no number: there `index` is the position
  of the file in the sorted list of the PNG files of its directory.
- `file`: the frame file name.
- `t`: the frame time in seconds from the start of the recording. `null`
  for a run frame.
- `sha256`: the SHA-256 of the frame file.
- `added_at`: the time when the case was added to the dataset, in ISO 8601
  with the UTC offset. It is not the time of the frame. Some frames show
  the same page at another horizontal position, so use this time to
  separate the cases. Each case must have it. For the 308 cases that were
  added before the key existed (2026-12-01), it is the author time of the
  first commit that has the case in this file.

  The horizontal position was measured on 2026-12-01 from the top left
  title and the title of the unit detail window, against their templates.
  A frame without one of these titles has no measured position. The 111
  measured frames that were added before 2026-11-27 have a shift of 0 px.
  In the frames that were added from 2026-11-27, the shift is not the
  same for all elements: the title of the unit detail window, in the
  middle of the screen, has -17 px in all 19 frames that show it. The
  top left title has -33 px in both frames that show it
  (run20261201-123714-1837 and -1861). The position of the other 179
  frames is not known. 13 of them were added from 2026-11-27.
- `screen`: the screen name, as in `assets/ui_stages/stages.json`.
- `transition`: `true` when the frame shows a transition.
- `auto`: the AUTO mode: `full` (blue), `semi` (red) or `manual` (white).
  `null` when the screen has no AUTO button, or when an effect covers the
  button so its mode cannot be read (`rec20261014-504`).
- `power_save`: `lock` (the power-save lock icon) or `dim` (the dimmed
  screen). `null` when the frame is not in power save. `screen` is the
  screen under the power-save overlay.
- `phase`: the faction of the phase, from the color of the title band at the
  top left: `player` (blue) or `non_player` (red or purple). `null` on a
  screen without that band.
- `map`: what the frame shows of the battle map. `null` when the user has
  not ruled the frame. A map cell counts when the frame shows the whole
  cell and the HUD does not cover it. A cell is (column, row); (0, 0) is
  the top-left corner of the box around the counted cells. Fields:
  - `cells`: the counted cells.
  - `borders`: the map edges that show in the frame (`top`, `bottom`,
    `left`, `right`).
  - `units`: one entry for each unit: `pos`, the cell of its footprint with the
    least column and the least row, and `size`, its width and height in cells.
    `pos` and `size` give the cells that the unit covers in the frame. A unit
    whose cells are not a rectangle lists the cells outside the rectangle in
    `extra`. The cells that select a unit are not in the dataset: one frame
    does not show them.
  - `cropped`: the units that the HUD or the frame edge cuts, with `pos` and
    `size` as in `units`. `pos` can be outside the counted cells. Only a unit
    with at least one counted cell is in the list. The counted cells of a cut
    unit are occupied, but the unit is not in `units`. The key is missing on a
    frame where the user has not ruled the cut units.
  - `controllable`: the `pos` of the units that show the chevron (the
    units the player can still move).
  - `selected`: the `pos` of the unit with the blue selection circle, or
    `null`.
  - `enemy_selected`: the `pos` of the enemy unit with the red selection
    circle, or `null`. The red circle shows when the player taps an enemy
    unit while no unit of the player is selected. The key is missing on a
    frame that the user ruled before the key existed.
  - `markers`: the cells of each marker: `move_range` (the double-line
    cells of the move range), `threat` (the exclamation mark) and
    `weapon_range` (the red cells of the weapon range), and
    `enemy_move_range` (the red cells around the enemy unit with the red
    selection circle: its move range). A cell that a unit occupies is not
    in the move range, also the cell of the selected enemy and a cell of a
    unit that is not in `units`.
- `elements`: the interpreter elements that the user ruled on the frame,
  one key for each element. A missing key means that the user has not
  ruled that element on the frame. A `null` value means that the user
  cannot rule it, for example because an effect covers the element.
  - `turn_box`: `present` or `absent`: the white TURN box at the top
    left.
  - `menu_key`: the ≡ menu key at the top right: `lit` (the player can
    tap it), `dark` (the key shows but it is dimmed) or `absent`.
  - `round_button`: the large round button at the bottom right, named by
    its text: `select_weapon` (選擇武裝), `attack` (攻擊),
    `attack_out_of_range` (攻擊 grayed under the 射程外 message),
    `select_action` (行動選擇), `activate` (發動), `start_battle`
    (開始戰鬥), or `absent`.
  - `top_left_title`: the battle title at the top left, the white text
    line above the TURN box: `player_phase` (我軍回合), `unit_move`
    (單位移動), `select_weapon` (選擇武裝), `battle_prep_attack`
    (戰鬥準備 -攻擊-), `battle_prep_response` (戰鬥準備 -應戰-),
    `enemy_phase` (敵軍回合), `skill` (技能), `other` (a readable title
    in the same font that is not a battle title, for example on the
    enhance lists), or `absent`.
  - `fast_forward`: the ▶▶ fast-forward key at the top right: `x2`, `x1`,
    `off`, or `absent`. The labeled frames show only `x2`.
  - `tap_to_next`: the "- TAP TO NEXT -" indicator at the bottom center:
    `present` or `absent`. It is not a button: while it shows, a tap
    anywhere on the screen skips ahead.
  - `enemy_panel`: the panel of an enemy unit at the top left, with a
    pilot block and a mech block: `present` or `absent`. The panel shows
    the enemy with the red selection circle, and also the target of an
    attack on the battle screens. A panel whose left block shows mech art
    instead of the pilot block is `absent`.
  - `unit_panel`: the panel of the selected unit at the top right, with a
    mech block and a pilot block: `present` or `absent`. A panel whose
    right block shows mech art instead of the pilot block is `absent`: it is
    not the same UI element.
  - `unit_list`: the "單位列表" button at the bottom right, which opens and
    closes the row of unit cards: `open` (the button shows ▽ above the
    card row), `closed` (the button shows ▲ at the bottom edge, and the
    card row is gone) or `absent`.
  - `overlay_frame`: the large frame of an overlay window, with the
    corner marks at the screen edges: `present` or `absent`. Overlays
    outside a stage show the same frame.
  - `unit_detail_title`: the title "單位設置詳情" at the top center of
    the unit detail window: `present` or `absent`.
  - `unit_detail_mech_card`: the mech card at the left side of a unit
    detail tab, with the mech art and the level: `present` or `absent`.
  - `unit_detail_pilot_card`: the pilot card below the mech card:
    `present` or `absent`.
  - `unit_detail_tabs`: the tab bar with "組合資訊", "武裝、技能" and
    "能力、OP", named by the blue tab: `state`, `action`, `ability`, or
    `absent`.
  - `unit_detail_bottom`: the buttons at the bottom center of the unit
    detail window: `close` ("關閉" in the center), `roster` ("關閉" on
    the left and a blue "選擇" on the right: the window opened from the
    roster, and "選擇" goes back to the map and selects the unit), or
    `absent`.

  An element counts only when the player can use it on the current
  screen. An element under an overlay or a blur is `absent`, also when
  its shape and color still show (rec20261014-776). `null` is only for a
  frame where the user cannot tell whether the element is there.

- `unit_panel`: what the panel of the selected unit shows, when
  `elements.unit_panel` is `present`, or `null` when it is `absent`.
  The key is missing when the user has not ruled the frame. A field is `null`
  when the panel does not show it. Names are as the panel shows them,
  with the cut mark '…'.
  - `mech`: `icon` (the color of the icon before the name: `red`, `blue`
    or `yellow`), `name`, `hp`, `en`, `hp_change` and `en_change` (the
    preview numbers over the bars, for example -12067), and `overlay`
    (other text over the block, for example `KILL` or `MP +0`).
  - `pilot`: `icon`, `name`, `mp` and `mp_max`, `state` (the word after
    MP, for example 一般 or 超一擊), `damage` (the percent of
    'DAMAGE +x%') and `chance_step` (the count of 'CHANCE STEP ×n').
- `enemy_panel`: what the panel of the enemy unit shows, when
  `elements.enemy_panel` is `present`, or `null` when it is `absent`. The
  key is missing when the user has not ruled the frame. The panel is at
  the top left, with the pilot block on the left and the mech block on the
  right. It has the fields of `unit_panel`; its icons are `gray` (⊖).
- `tap_mark`: the mark that a tap on an empty map cell leaves: the cell
  fills with blue, and a terrain box with a down-pointing triangle shows
  above the cell. `null` when the frame shows no mark. The key is missing
  when the user has not ruled the frame. Fields:
  - `point`: a screen point (in frame pixels) in the marked cell. The
    point gives the cell through the grid of the frame, because a frame
    without a ruled `map` has no ruled cell origin.
  - `terrain`: the terrain icons in the box, from left to right: `atmospheric`
    (cloud), `ground` (mountain), `space` (planet), `surface` (waves) and
    `underwater` (water). `null` when the box is outside the frame.
- The reading blocks of the unit detail pages, one key for each block of
  'ModelReadingBlock'. A missing key means that the user has not ruled the
  frame. A `null` block means that the frame does not show the block. In a
  block, a field is `null` when the block does not show it, for example the
  level of an enemy unit.
  - `total_power`: the number after "總戰鬥力" above the cards of the three
    tabs.
  - `mech_condition`: the current condition of the mech on the summary page:
    `level` (LV, only on a unit of the player), `hp`, `en`, `movement` (移動力)
    and `power` (戰鬥力).
  - `pilot_condition`: the current condition of the pilot on the summary
    page: `level`, `sp`, `mp` and `mp_max`, `state` (the word after MP, for
    example 一般), `damage` (the percent of 'DAMAGE+x%'), `power` (戰鬥力),
    `support_attack` (the count of bullet icons after "支援"),
    `support_defense` (the count of shield icons after "支援") and
    `chance_step` (the count of CS icons under "CHANCE STEP LIMIT"). One icon
    is one count. The text "5/5" after an icon is not read. A page without
    the "支援" row has 0 for both support counts.
  - `terrain_adaptability`: the row '地形適性' of the summary page:
    `grades`, the symbol of each terrain (○ is 3, △ is 2 and － is 1), and
    `current`, the terrain inside the blue frame, where the unit is now.
  - `faction_label`: the text of the colored label under '移動力', `我軍` or
    `敵軍`.
  - `mech_parameters`: the left column of the three tabs, next to the mech
    card: `level` (the LV on the card), `hp`, `en`, `movement` (移動力),
    `attack` (攻擊力), `defense` (防禦力) and `mobility` (機動力).
  - `pilot_parameters`: the left column next to the pilot card: `level`,
    `ranged` (射擊值), `melee` (格鬥值), `awaken` (覺醒值), `defense`
    (守備值), `reaction` (反應值) and `sp`.

  A field of `mech_parameters` or `pilot_parameters`, other than `level`,
  is `{"value": n, "kind": k}`. The tabs show a number with a bonus in turn
  as the total and as the bonus. `kind` tells which one the frame shows:
  `total` (no mark: the number has no bonus), `raised_total` (▲: the total
  with the bonus) or `bonus` (+: the bonus only). A number that fades in or
  out is read as the frame shows it.

  - `weapon_skill_list`: the list of the '武裝、技能' tab. `top` and
    `bottom` are frame rows.
    - `headers`: the section headers whose blue bar the frame shows whole:
      `section` (`weapons`, `mech_skills` or `pilot_skills`) and `top`, the
      top row of the bar.
    - `weapons`: the weapon cards: `range`, `power` and `en` of the card.
    - `skills`: the skill cards: `level` and `sp`, or `null` when the card
      does not show them.
    - `cut`: in a header, a weapon card or a skill card, `top` or `bottom`
      when the list edge cuts the item on that side. Then `top` or `bottom`
      is the first or the last row that the frame shows, and the values are
      the values that the frame shows. An item without `cut` shows whole.
      A cut header whose icon and word the frame does not show has
      `section` `null`. The case records only what the frame shows; the
      section of an item comes from the planner, not from the case.
    - `empty`: the '無' text that a section shows when it has no card:
      `top` and `bottom` of the text.
    - `order`: the items of the lists from the top of the frame to the
      bottom, as references such as `headers[0]` or `skills[1]`.

    A case without `order` lists only the items that the frame shows
    whole, and has no `cut` and `empty`.
  - `weapon_info`: the content of the '武裝詳情' page: `name`,
    `damage_types`, `categories`, `level`, `ex` (the EX badge), `range`,
    `power`, `en`, `hit`, `critical`, `ammo`, `target`, and the text lines
    of `effect`, `limit` and `core`. `grid` holds the range grid: `size`,
    one text line for each row with one token for each cell (`.` for no
    mark, `U` for 使用地點, `S` for 選擇地點, `R` for the RANGE fill, `E`
    for the 效果範圍 fill, `M` for the move path: the light chevrons on the
    效果範圍 fill of a weapon that moves the unit after it is used), and
    `origin`, the (column, row) of the selected 使用地點.
  - `ability_list`: the elements of the '能力、OP' tab. Only the elements
    that the frame shows whole are in the lists. `top` and `bottom` are frame
    rows.
    Each title, panel and icon also has `section`, the section of its card
    in the whole list. An element above the first header of the frame has
    the section of the header above it in an earlier frame.
    - `headers`: the section headers whose blue bar the frame shows whole:
      `section` (`mech_abilities`, `pilot_abilities` or `optional_parts`)
      and `top`, the top row of the bar.
    - `none`: the sections that show only a centered '無'.
    - `titles`: the title of each card: the name line of a card, or the
      sub-heading of a group such as 'EX角色能力'. `top` is the top row of
      the card, `bottom` the last row of the rule under the name, `level`
      (`null` when the name line shows no 'LV'), `group` (true for a
      group sub-heading), and `name`, the text lines of the whole name
      line, with the 'LV' text when the line shows it.
    - `panels`: the description panels: `top`, `bottom`, `lines`, the text
      lines of the panel without its chip, and `chip`, or `null` for a
      panel without a chip. A chip has `kind` (`tag` or `series`), `label`,
      the kind word as the game shows it ('TAG' or 'SERIES'), and `text`,
      the text of the chip.
    - `icons`: the icon tiles and the group portraits: `top` and `bottom`.
  - `mech_property_list`: the rows of the '裝置一覽' window: `rows` with
    `top`, `bottom`, `name` and `description` (the text lines) of each
    whole row, and `cut`, true when the list bottom cuts a row.
  - `mech_property_slot`: true when the '裝置' slot of the summary shows an
    icon.

## Later work

Cases with cropped images of the recognition target come in a later
version.
