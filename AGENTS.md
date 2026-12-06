# ggge_ai agent rules

Follow all project rules in `CLAUDE.md` and the skills under `.agents/skills/`
and `.claude/skills/`.

## Images

- Do not read or recognize images in the main session.
- First use a check without sight: the interpreter, a parser, a template score,
  or pixel values.
- When you must look at an image, follow the `image-inspection` skill: start a
  read-only subagent on a small, fast model (`flash` or `flash_lite` in
  Antigravity; `haiku` in Claude Code) with the image paths and neutral
  questions, and have it return a text summary that separates observations from
  inferences.
- When the user must judge an image, send the file path to the user.

## Where to record rules

Record each rule and user preference for this project in `CLAUDE.md`,
`AGENTS.md`, or another file tracked in this repository. Do not store project
rules in machine-local memory directories outside the repository.
