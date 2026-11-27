# Drafted frames

This directory holds frames and rulings that Claude drafted. The user did not
rule them yet. The tests of the ability and mech property survey read these
cases.

The user reviews each row. A row that the user accepts moves to
`data/labeled/`: copy the frame into `data/labeled/frames/` and add the row
to `data/labeled/cases.jsonl` in the format of that directory. Then remove
the row from this directory.

## Source

The frames come from device screenshots of 2026-11-27 in
`data/datasets/ability_tab_20261127/` (not in git). The unit is our
'V2突擊暴風鋼彈 (EX)', with the pilot '胡索・艾溫'. The values come from
the text reports of a vision subagent that read the frames. The rows and
the levels of `ability_list` and `mech_property_list` come from the OpenCV
reading, checked against the frames.

## Files

- `frames/`: the full frames, 2340x1080 PNG.
- `cases.jsonl`: one row for each frame.
- `texts.jsonl`: the text of each crop that the text reader reads, for
  `scripts/benchmark_text_reader.py`: `crop` (the case ID and the crop name),
  `kind` (`name`, `text` or `chip`) and `lines`. The script cuts each crop from
  the frame of its case with the OpenCV parser. The crop names are
  `title<n>` (the name line without the level), `panel<n>` (the lines of a
  panel without its chip), `panel<n>/chip` (two lines: the kind word, then the
  text), `row<n>/name` and `row<n>/description`. `<n>` is the index in the
  reading of the frame. Each element has one crop, from one frame that shows
  it whole. The lines use half-width `%`, `+` and `()` as the labeled texts do,
  except where the frame shows full-width parentheses.

## Fields of `cases.jsonl`

- `id`: the case ID.
- `source`: the directory of the source frame.
- `frame`: the frame path, relative to `data/`.
- `sha256`: the SHA-256 of the frame file.
- `screen`: the screen name, as in `assets/ui_stages/stages.json`.
- `ability_list`: the elements of the '能力、OP' tab. Only the elements
  that the frame shows whole are in the lists. `top` and `bottom` are frame rows.
  - `headers`: the section headers whose blue bar the frame shows whole:
    `section` (`mech_abilities`, `pilot_abilities` or `optional_parts`)
    and `top`, the top row of the bar.
  - `none`: the sections that show only a centered '無'.
  - `titles`: the title of each card: the name line of a card, or the
    sub-heading of a group such as 'EX角色能力'. `top` is the top row of
    the card, `bottom` the last row of the rule under the name, `level`
    (`null` when the name line shows no 'LV'), and `group` (true for a
    group sub-heading).
  - `panels`: the description panels: `top`, `bottom`, and `chip`, the
    chip kind (`tag` or `series`), or `null` for a panel without a chip.
  - `icons`: the icon tiles and the group portraits: `top` and `bottom`.
- `mech_property_list`: the rows of the '裝置一覽' window: `rows` with
  `top` and `bottom` of each whole row, and `cut`, true when the list
  bottom cuts a row.
- `mech_property_slot`: true when the '裝置' slot of the summary shows an
  icon.
