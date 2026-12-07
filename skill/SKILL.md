---
name: look-matcher
description: Recreate the look of a reference image with local image models and hand back the recipe (prompt, model, settings, ComfyUI workflow). Use when the user gives an image (or a folder of images) and asks to match, recreate, reverse-engineer or find the prompt for its look or style, or to continue a Look Matcher run.
---

# Look Matcher

The user gives you one image. You find the prompt, model and settings that recreate its look as closely as
possible, on this PC, with no help from the user. **The image is the only input you need.** Do not ask the user
for a prompt, a description or settings. If they add a note, use it; never wait for one.

The `look-matcher` MCP tools do the work and keep the record:
- `start_match(image)` starts a run and describes the reference (a local vision model looks at it).
- `attempt(run_id, model, prompt, reasoning, ...)` renders one image, scores it against the reference and returns
  the vision model's critique of the differences.
- `status`, `history`, `check_attempt`, `list_models`, `finish`.

**You make every decision**: every prompt, what to change each round, which model, when to stop.
The `reasoning` you give each attempt is shown to the user in the final record, so make it specific.

## 1. Read the reference

Call `start_match` with the full image path. If the description is missing because the vision model is loading,
call `analyze_reference` until it is there.

You can also open the reference image yourself (the path is in the answer). Look at it. Decide:
- the medium (photo, film photo, painting, 3D, vector, ink...),
- the 3 to 5 things that define the look (for example: hard on-camera flash, crushed blacks, warm skin, 35 mm grain).

## 2. First attempt

Call `list_models` once to see the models and their prompt style.

Write the first prompt from the description's PROMPT line, corrected with what you saw yourself. Follow the
model's prompt style. Put the most important look words early. Then call `attempt`.
If there are several models, try the same idea on each one (adapted to each model's style) and keep the best one
or two for the next rounds.

## 3. Rounds

Each round:
1. Read the scores and the critique of the last attempt. Compare with the best attempt so far (`vs_best_before`).
2. Pick **one or two changes**, aimed at the biggest gap. Use the score parts to find it:
   - `content` low: the subject or scene is wrong. Fix what is shown first.
   - `style` low: medium, texture or rendering is off (photo vs painting, grain, line quality).
   - `color` low: palette, warmth, saturation, lightness (`lightness_gap` > 0 means the reference is lighter).
   - `composition` low: framing, subject position, camera angle, distance.
3. Always build on the **best** attempt so far, not on the last one, unless the last one is the best.
4. Call `attempt` with the new prompt and a `reasoning` like:
   "Best was #4 (71.2). Critique: reference light is harder and cooler. Added 'hard on-camera flash, cool white
   balance', removed 'golden hour'."

Keep the seed the same while you change the prompt, so a score change comes from your change.
Change the seed only to check that a good prompt is not a lucky seed.

## 4. Explore when stuck

`progress.plateau` is true when the best score has not risen for several rounds. Then make a **bigger** change
instead of small word edits: rewrite the prompt with a different structure (lead with the medium, or with the
light), try another model, a LoRA from `list_models`, or another CFG or step count.

## 5. Stop

Stop when `progress.should_stop` is set (target score, round limit or time budget), or earlier when you judge,
after looking at both images, that the match is as close as you can get. Always keep the best attempt.

Then call `finish(run_id, summary)`. The summary is two or three plain sentences for the user: what made the
difference (for example "The key was adding hard flash and 35 mm grain; the first prompts were too warm.").

## 6. Answer the user

Tell the user, briefly:
- the best score and the attempt number,
- the final prompt and model, and the settings that differ from the defaults,
- the summary,
- where the files are (`recipe.json`, `best.png`, `best_workflow_api.json`).

## If something fails

- An attempt says `rendering`: call `check_attempt` until it has a result.
- `error` mentioning ComfyUI not reachable: tell the user to start ComfyUI, then stop.
- A failed render: read the error, fix the setting, try again once.
- Do not start a new run to continue an old one: pass its `run_id`, or "latest".
