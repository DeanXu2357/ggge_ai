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

## Fields of `cases.jsonl`

- `id`: the case ID.
- `source`: the directory of the source frame.
- `frame`: the frame path, relative to `data/`.
- `sha256`: the SHA-256 of the frame file.
- `screen`: the screen name, as in `assets/ui_stages/stages.json`.
- `weapon_skill_list` and `weapon_info`: the reading blocks, in the format
  of `data/labeled/README.md`.
