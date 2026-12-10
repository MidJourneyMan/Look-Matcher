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
- `try_drafts(run_id, reasoning)` renders the prompts the vision model wrote, exactly as written: the first
  drafts at the start, a fresh look when the run is stuck. You pass no prompt.
- `try_seeds(run_id)` renders the best prompt with 4 new seeds in one call; `try_variants(run_id, prompts,
  reasoning)` renders 2 to 4 different prompts in one call, and with `models` one prompt on 2 to 4 models.
  Each counts as one round. No render is made twice: a prompt you send again gets new seeds.
- `status`, `history`, `check_attempt`, `list_models`, `finish`.

**You make every decision**: every prompt, what to change each round, which model, when to stop.
The `reasoning` you give each attempt is shown to the user in the final record, so make it specific.

## 1. Read the reference

Call `start_match` with the full image path. If the description is missing because the vision model is loading,
call `analyze_reference` until it is there.

Then open the reference image yourself (the path is in the answer) and look at it. The description can be wrong:
the vision model sometimes describes a typical picture of that kind instead of this one, especially the layout and
the medium. `medium_guess` is a second opinion on the medium from the scoring model. Check both against what you see
and decide:
- the medium (photo, film photo, painting, 3D, vector, ink comic...): look for drawn outlines, hatching, flat color,
  brush strokes. When the two opinions disagree, keep both for the first drafts,
- the layout: what is on the left, center and right, at the top and bottom, how big, where the horizon is,
- the 3 to 5 things that define the look (for example: hard on-camera flash, crushed blacks, warm skin, 35 mm grain).
Only put in the prompt what you can see in the reference. When you are not sure what something is, describe its
shape and color ("a staff topped with curved black claws"), not a guess ("a crow"): a wrong guess gets drawn in
every attempt.
Never write "no hood" or "without a crown": these models have no negative prompt, and naming a thing can draw it.
Say what is there instead ("a bald, uncovered head"), early in the prompt. Character types like "lich", "wizard"
or "monk" bring their usual look along (hood, crown, staff): when the image model keeps adding something, replace
those words with a plain description ("a tall bald old man").
Put the layout in the prompt in plain words ("a tall cliff fills the left third, a waterfall in the center").
Left and right always mean **of the picture**, as you look at it: write "a staff on the left of the picture", never
"in his left hand" (image models put the figure's left hand on the right of the picture). When an answer has a
`mirrored` line, left and right are swapped: fix the positions before anything else.
The composition score compares what is in each part of the frame (a 4 x 4 grid), so the layout matters as much
as the style.

## 2. First attempt

Call `list_models` once. Each model has a `best_for` line and a `prompt_style`: no model wins everywhere (in tests,
Ideogram 4 was far ahead on a vintage poster, FLUX 3 Klein on neon line art, Krea 2 on a landscape photo).

The first idea decides the whole run, and the medium and the model most of all.
Every run starts fresh. Even if you remember this image from an earlier session, do not start from the old
prompt: it holds the run where the old run got stuck.
1. **The vision model's drafts.** `start_match` returns `first_drafts` (`analyze_reference` does, when the vision
   model was still loading): four prompts written by the vision model while looking at the image, the two likeliest
   media, each described twice in different words. Call `try_drafts(run_id, reasoning)`: it renders all four
   exactly as written. Do not rewrite them: their differences are the point, and your own drafts come next.
2. **Your own drafts.** Write 2 or 3 first drafts of your own and call `try_variants`, on the model whose
   `best_for` fits best. Look at the reference and describe it in your own words, with the look words you would
   use for this medium (technique, texture, palette, light). Do not reuse the vision model's sentences. In tests,
   the vision model's drafts won on about half of the images and the agent's own on the other half: that is why
   both are tried.
3. **Three models.** Take the best prompt so far and call `try_variants` with that one prompt and `models` set to
   the 2 to 4 models whose `best_for` fits the look (for example `models: ["ideogram4", "krea2_turbo",
   "moss_image"]` for a poster). The answer's `result` line says which model is ahead **on average over its
   seeds**: continue on that model. One high render on a model whose other seed scored much lower is a lucky
   seed, not a better model; it stays the best result so far, and you keep working on the model that is ahead
   on average. When a later answer has a `keep_model` line, follow it.

(No `first_drafts` in the answers: write three drafts yourself, each opening with a **different medium** taken from
`medium_guess` and the description, with the same subject and layout, and call `try_variants`.)

Follow each model's `prompt_style`: Ideogram 4 works best with its JSON caption, Anima wants its quality prefix.
Put the most important look words early. An answer saying the image was blocked by a safety filter means: reword
the prompt (for Ideogram 4, use the JSON caption).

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

How to read the total (`scores.verdict` says it in words): about 93 is what two renders of the same prompt
with different seeds score against each other, so 90+ is as close as it gets; 85 is very close; 75 is close;
an unrelated image scores about 15. A gain of 2 points or less can be luck.

Each answer has a `medium` line: what the scoring model reads the render as, and the reference as. If they differ,
the medium is wrong, and no word change elsewhere will fix it: name the reference's medium early in the prompt.

Keep the seed the same while you change the prompt, so a score change comes from your change.
The seed decides much of the layout, though: when `composition` is the weakest part, call `try_seeds`. If a new
seed wins, it becomes the run's seed and later attempts use it. To see more seeds of the best prompt, call
`try_seeds`, not `try_variants` with the same prompt several times: a round of `try_variants` is for 2 to 4
different prompts.
When an attempt's answer has a `tip`, follow it.
When it has `not_in_reference` or `remove_from_prompt`, the render shows things the reference does not have: check the
reference and delete those words from the prompt before any other change. Never add something because the critique
names it; the critique lists what the attempt has, not what to add.

## 4. When the run is stuck

`progress.plateau` is true when the best score has not really risen for several rounds. Small word edits will not
change that. The tools then send a **fresh look**: the answer has a `tip` and `fresh_look.prompts`, new prompts
written by the vision model. Some are your best prompt, corrected after it compared the best render with the
reference; below a score of 80, some are written from scratch. Call `try_drafts(run_id, reasoning)`: it renders
them exactly as written. Then build on whichever prompt scores best, even when it is not yours.
Between fresh looks, make bigger changes yourself: clearly different rewrites of the best prompt (one that leads
with the layout and sizes, one that leads with the medium, one much shorter), another model, or a LoRA from
`list_models`.

## 5. Stop

Always make at least `progress.min_rounds` attempts, even if the first one scores well: a good first score
can still be improved, and `finish` refuses earlier. After that, stop when `progress.should_stop` is set
(target score, round limit, time budget, or no new best for several rounds, fresh looks included). You may stop
earlier only when the score is at least 80, 3 rounds in a row brought no gain and no fresh look is waiting to be
tried; below 80, keep trying bigger changes (other models, clearly different rewrites, new seeds) until the
automatic stop: `finish` refuses earlier.
Always keep the best attempt.

Then call `finish(run_id, summary)`. The summary is one or two short plain sentences for the user: what made the
difference (for example "The key was adding hard flash and 35 mm grain; the first prompts were too warm."). Do not
repeat the prompt or the scores: the report shows them.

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
