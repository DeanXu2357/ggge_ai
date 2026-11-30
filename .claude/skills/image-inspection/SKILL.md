---
name: image-inspection
description: Rules for inspecting images in this repository. Never read or recognize images in the main session; always delegate image inspection to a small-model subagent that summarizes the image as text and reports back to the main session.
---

# Image Inspection

Do not read, open, or recognize images in the main session. Images consume
large context and remain in every subsequent turn of the main conversation.

## Procedure

1. First run a non-visual check: use the interpreter, a parser, a template
   score, or pixel values from a script.
2. If you must inspect an image visually, launch a read-only subagent on a
   small, fast model (`haiku` in Claude Code; `flash` or `flash_lite` in
   Antigravity).
3. Give the subagent the exact image file paths and neutral, concrete
   questions.
4. Require the subagent to return text only, separating direct visual
   observations from inferences.
5. Use only the text summary in the main session. Never call Read or any
   image-loading tool on the image file from the main session.
6. If the user must judge an image, give the file path to the user.
