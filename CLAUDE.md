# ggge_ai project rules (read before each session)

The project plays 'SD Gundam G Generation ETERNAL' automatically and
clears stages. Device: USB phone R5CRC37JBYJ, landscape 2340x1080.
Architecture: two-layer GOAP. Stack: Python 3.12+ with uv, OpenCV
template vision.

## Session rules

### Device

- adb: `ADB_LIBUSB=1` is enforced via the `env` block in
  `.claude/settings.json`. If an adb server may already be running without
  it, `adb kill-server` first, then confirm with `ps -T -C adb` that the
  `device poll` thread is gone before trusting the connection.

### Images

Follow the `image-inspection` skill (`.claude/skills/image-inspection/SKILL.md`
and `.agents/skills/image-inspection/SKILL.md`):

- Do not use Read on an image in the main session. Images use many
  tokens and stay in the context of each later turn.
- First use a check without sight: the interpreter, a parser, a
  template or pixel values.
- When you must look at an image, start a read-only subagent on a small,
  fast model (`haiku` in Claude Code; `flash` or `flash_lite` in
  Antigravity). Give it the image paths and neutral questions. It
  returns only a text summary, and it separates what it sees from what
  it infers. This rule is the permission to start that subagent.
- When the user must judge an image, send the file path to the user.

### Where to record rules

Record each rule and each user preference for this project in
`CLAUDE.md`, `AGENTS.md`, or another file of this repository. Do not use
machine-local memory directories outside the repository. The user cannot
see them in the repository, and they do not move to another computer.

### Terminology

Use one term for one concept. Do not switch to a synonym after the
first use. The term bindings, in English and in Traditional Chinese,
are in `docs/reference/terminology-map.md`. When you need the term for a
concept in the other language, look it up there.

The map is a record of settled ambiguity, not a dictionary. Add a row
only when all three tests pass:

- The word is ambiguous inside this project: two readings, two
  translations, or a game UI word that differs from the common word.
- The ambiguity was settled by the user, and the row records the
  settlement so that a later session uses the same reading.
- The code and the spec cannot settle it: a Go identifier, a package,
  a file, a wire field, or a step inside one function is never a
  term.

A row holds the two names and one sentence that states the settled
reading. Do not add a Go pointer, a date, or a history to the row.
The commit message holds those. When you are not sure, do not add the row.

### Commit message

Write commit messages with the `/commit-message` skill. Its rules apply
to every commit, also to a commit made without the skill.

Project facts the skill does not carry:

- Write in American English. Do not use a conventional-commit prefix.
- Write code identifiers and game UI words in their original form, in
  quotes ('SCREEN_CENTRE', 'relocalise', '顯示方格'). Quotes are the
  only exemption from the spelling check and the non-English check.
- Cite project sources: commit hash, issue number, run directory.

The hook `scripts/check_commit_msg.py` checks length, capitalization,
punctuation, backticks, and spelling. A rejected message prints the
reason. Install the hook one time:
`git config core.hooksPath .githooks`.

### Code comments

This section applies to all comments and docstrings in this repository.

Step 1 — existence check. Do this check before you write a comment:

- Write a comment only when the code cannot show the fact.
- Do not write a comment that explains the flow. Change the code until
  the code shows the flow.
- Do not write a comment that records the history. Record the history in
  the git commit message.
- When you are not sure, do not write the comment.

Step 2 — style for the two types that pass the check:

1. Why-comment: it explains a decision that looks wrong but is correct.
   Write why-comments in the Google developer documentation style.
2. Warning comment: it marks a solution that applies only to a special
   case. Write warning comments in the ASD-STE100 style: short
   sentences, active voice, one fact in each sentence.

### Document types

Each file in `docs/` declares its type in a label line under the
title: `> Type: <type>—<maintenance contract>`. The types and their
contracts:

- requirements: outcomes only; see the next section.
- reference: facts about the game, the device, or the data. Drift is
  a bug: when reality changes, change the document.
- spec: the authoritative description of an implemented mechanism or
  format.
- explanation: intent and boundaries. The document must carry a
  status note when reality diverges from the intent.
- working: an issue-scoped working document in `docs/roadmaps/`. It
  dies with the issue: deleted after user approval, before the merge
  that closes the issue. A merge of an issue that closes in parts
  keeps the document.

Rules for reference documents:

- Write new reference text in the ASD-STE100 style.
- Accuracy comes first. State only verified facts. Mark an unverified
  statement as a hypothesis and give its source.
- When a document settles an ambiguous word, add the row to
  `docs/reference/terminology-map.md` in the same change. The tests
  are in the Terminology section.

### Requirements documents

Identification. A document is a requirements document when it passes
all three tests:

- The document answers "why do we build this" or "what problem does
  it solve".
- The document does not select a solution. A document that explains a
  selected solution is an explanation document, not a requirements
  document.
- The document states each requirement as an outcome. Test procedures
  and measured values belong in a spec document, not here.

Rules:

- Location: put requirements documents in `docs/requirements/`.
- Style: write new requirements documents in English, in the Google
  developer documentation style.
- Gate: `vale docs/requirements/` must report zero errors before you
  commit a change there. Install one time: put the 'vale' binary on
  PATH, then run `vale sync` at the repo root. Project words go in
  `.vale/styles/config/vocabularies/ggge_ai/accept.txt`.
- The legacy document `docs/requirements/base.md` stays in
  Traditional Chinese (frozen corpus). Vale checks only its Latin
  words.

### Tests

- Default to single-process execution: do not put `-n` in `pyproject.toml`.
  Local parallel runs are opt-in via `pytest-xdist` (for example,
  `uv run pytest -n 8 -q`; on this 16-core host `-n 8` is the sweet spot,
  while `-n 16` saturates memory bandwidth).
- `pyproject.toml` sets `addopts = ["--dist=loadgroup"]`, which is a no-op
  without `-n` and enforces `xdist_group` markers when `-n` is passed.
- When you change an existing test, keep its intent apart from its
  assertions. A dataset can record facts for work that is not built yet
  (for example the cut items of a list). An existing test asserts only
  the concepts that the code implements now. It leaves the facts for the
  future work out of its assertions.
- Do not add cross-file shared caches of SUT outputs. Keep test files
  independent so failures trace directly to the code under test.
- Isolate tests that touch external state with `tmp_path` or unique
  per-test IDs (such as DB stamps and stage IDs). Use
  `pytest.mark.xdist_group("<name>")` when tests must run serially in one
  worker (shared file writes such as `--update-tolerance-baseline`,
  module-scoped fixtures, or an existing file-local `@functools.cache`).
- Under xdist, `tests/conftest.py` caps OpenBLAS/OMP/OpenCV to 1 thread per
  worker and forwards `TALLIES` summaries from workers to the controller
  via `workeroutput`.

## Common commands

- Tests (single-process default): `uv run pytest -q`
- Tests (local parallel): `uv run pytest -n 8 -q`
- Run logs: `data/runs/<timestamp>/` (gitignored)
