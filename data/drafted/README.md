# Drafted frames

This directory holds frames and rulings that Claude drafted. The user did not
rule them yet. The tests of the weapon and skill survey read these cases.

The user reviews each row. A row that the user accepts moves to
`data/labeled/`: copy the frame into `data/labeled/frames/` and add the row
to `data/labeled/cases.jsonl` in the format of that directory. Then remove
the row from this directory.

## Source

The frames come from device screenshots of 2026-11-26 in
`data/datasets/weapon_skill_tab_20261126/` (not in git). The unit is our
'V2突擊暴風鋼彈 (EX)', with the pilot '胡索・艾溫'. The values come from
the text reports of a vision subagent that read the frames.

## Files

- `frames/`: the full frames, 2340x1080 PNG.
- `cases.jsonl`: one row for each frame.
- `texts.jsonl`: the text of each crop that the LLM reads, for
  `scripts/benchmark_text_reader.py`: `crop` (the case ID and the crop
  name), `kind` (`name` or `text`) and `lines`. The text comes from
  vision subagent reports and was checked on enlarged crops where two
  reports differed.

## Fields of `cases.jsonl`

- `id`: the case ID.
- `source`: the directory of the source frame.
- `frame`: the frame path, relative to `data/`.
- `sha256`: the SHA-256 of the frame file.
- `screen`: the screen name, as in `assets/ui_stages/stages.json`.
- `weapon_skill_list`: the list of the '武裝、技能' tab. Only the items that
  the frame shows whole are in the lists. `top` and `bottom` are frame rows.
  - `headers`: the section headers whose blue bar the frame shows whole:
    `section` (`weapons`, `mech_skills` or `pilot_skills`) and `top`, the
    top row of the bar.
  - `weapons`: the weapon cards: `range`, `power` and `en` of the card.
  - `skills`: the skill cards: `level` and `sp`, or `null` when the card
    does not show them.
- `weapon_info`: the content of the '武裝詳情' page: `name`,
  `damage_types`, `categories`, `level`, `ex` (the EX badge), `range`,
  `power`, `en`, `hit`, `critical`, `ammo`, `target`, and the text lines of
  `effect`, `limit` and `core`. A value is `null` when the page does not
  show it. `grid` holds the range grid: `size`, one text line for each
  row with one token for each cell (`.` for no mark, `U` for 使用地點, `S`
  for 選擇地點, `R` for the RANGE fill, `E` for the 效果範圍 fill), and
  `origin`, the (column, row) of the selected 使用地點.
