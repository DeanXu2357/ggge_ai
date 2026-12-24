---
name: survey-map
description: Shows the battlefield that one survey run read, as a map page with the units, the terrain and a window with the data of each unit. Use when the user wants to see or check the result of a stage survey in data/runs/.
---

# Survey map

You start this skill by hand, after a survey run. The main loop does not
use it. The page shows only what the run read. An unread value stays
unread.

## Needs

- A run directory `data/runs/<timestamp>` with `survey_result.json`. Each
  finished survey writes this file, also when its data is not complete.
- The directory `crops/` of the same run. An unread text shows its crop.

The script reads only these files. It uses no text reader, no key, no
database and no kept frame.

## Steps

1. Build the page.

   ```sh
   uv run python .claude/skills/survey-map/build_survey_page.py data/runs/<timestamp>
   ```

   The step is complete when the script prints `survey page:`. When the
   script says that the run has no `survey_result.json`, the survey did not
   finish, or the run is older than this file. Tell the user, and show no
   page.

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

3. Give the user the link, the result (complete or not complete) and each
   item that the page lists under 「這次沒讀到的資料」. Tell the user the
   limits below.

## Limits of the data

- A complete survey has each required value of
  `docs/spec/battle-input-data.md`. That document also lists the known
  gaps. A complete survey does not make a simulation exact.
- Only the result file holds our units. The database does not hold them.
- 「—」 is a value that the run did not read or that the game did not
  show. Only the list of the missing data tells which values are required.
- The terrain from the blue frame of a unit is experimental. The cell can
  have more terrains.
