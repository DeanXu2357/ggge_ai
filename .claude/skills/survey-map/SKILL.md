---
name: survey-map
description: Shows the battlefield that one survey run read, as a map page with the units, the terrain and a window with the data of each unit. Use when the user wants to see or check the result of a stage survey in data/runs/.
---

# Survey map

You start this skill by hand, after a survey run. The main loop does not
use it. The page shows only what the run read. An unread value stays
unread.

## Needs

- A run directory `data/runs/<timestamp>` with a finished survey. The run
  used `--trace-plans` and `--keep-frames`.
- The text reader of `config/text_reader.yaml`. For `anthropic`, set
  `ANTHROPIC_API_KEY`. The script sends each text crop to the reader
  again (121 crops for UC HARD 1).

## Steps

1. Build the page. UC HARD 1 takes about 2.5 minutes.

   ```sh
   uv run python .claude/skills/survey-map/build_survey_page.py data/runs/<timestamp>
   ```

   When the key is in the sops file as `MY_ANTHROPIC_API_KEY`:

   ```sh
   sops exec-env ~/.config/.gks/all-keys.yaml 'ANTHROPIC_API_KEY="$MY_ANTHROPIC_API_KEY" \
     uv run python .claude/skills/survey-map/build_survey_page.py data/runs/<timestamp>'
   ```

   The step is complete when the script prints `survey page:`. The script
   reads the kept frames again and stops when a planner step is not the
   logged step. Then the code is not the code of the run. Tell the user
   the two steps and the code version from the message, and show no page.

2. Show the page. The files are in `data/runs/<timestamp>/survey_page/`.

   - With the Artifact tool: publish `page.html` with `survey.json`
     beside it. Set `root` to the `survey_page` directory and the icon to
     `map`. To update a page, give its URL.
   - Without it, serve the directory. The page loads `survey.json`, so
     it does not work as a local file.

     ```sh
     python3 -m http.server 8000 --bind 127.0.0.1 \
       --directory data/runs/<timestamp>/survey_page
     ```

     Open `http://127.0.0.1:8000/page.html`. To open it from another
     device on Tailscale, bind to the address from `tailscale ip -4`.
     The server has no password.

3. Give the user the link and each item that the page lists under
   「這次沒讀到的資料」. Tell the user the limits below.

## Limits of the data

- The run does not keep the answers of the text reader. The page shows
  new answers for the crops of the run. They can be different from the
  answers in the run. A text that the run did not read stays unread. An
  unread text shows its crop.
- The run compares the names of the units as images. The page shows those
  images.
- For a unit that the player controls, the survey reads only the summary
  page. It has no name, parameters or weapons.
- 「—」 is a value that the run did not read or that the game did not
  show.
- The terrain from the blue frame of a unit is experimental. The cell can
  have more terrains.
