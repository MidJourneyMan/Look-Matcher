# A real run: a night street photo

One finished run. PPLX 27B, running locally in Perplexity Portable Computer, made every decision below. This page
was written by a script from the run's own files; no prompt, score or reason was edited by hand. It is one of the 45 benchmark runs described in the
[main README](../../README.md#results-so-far), and the one with the highest score.

| Reference | Best match |
|---|---|
| ![The reference image](reference.jpg) | ![The best match](best.jpg) |

**85.6 out of 100** ("very close") with **FLUX 3 Image Klein**, after 10 rounds and
45 renders in 7 minutes. The run stopped by itself: target score 85 reached.

| Part of the score | |
|---|---|
| content (what is shown) | 93.4 |
| style (medium, texture) | 83.4 |
| color (palette, light and dark) | 85.8 |
| composition (what is where) | 72.9 |

## The recipe

Model: **FLUX 3 Image Klein** · seed 844089 · 16 steps · CFG 1.0 · euler / simple · 1104 x 960

> Vibrant realistic photograph with sharp focus and bright saturated neon highlights of a busy Asian city street corner at night. The top quarter of the frame is dark night sky visible between two rows of dense old buildings. In the center, a vertical stack of 4 neon signs hangs from top to bottom: a small red sign with Chinese characters at the very top, a large blue sign with red Chinese characters below it, a sign reading "Koon Nam Wah Bridal" with red Chinese characters, and a green sign with red Chinese characters. A moderate crowd of pedestrians fills the lower third, crossing the road. Buildings tightly packed on both sides, facades in warm red and orange light. Deep shadows, bright saturated neon highlights, sharp focus, eye-level 35mm lens, energetic urban mood.

- [recipe.json](recipe.json): the prompt, the model, the settings and the model files.
- [best_workflow_api.json](best_workflow_api.json): the ComfyUI workflow that makes the picture again (Workflow > Open).

## What made the difference, in the agent's words

> The reference is a night street photograph in a dense Asian city (Kowloon) with stacked neon signs, a crowd crossing the road, warm red glow, and a dark sky gap at top. The winning model was flux3_klein, with a prompt emphasizing: a few stacked neon signs in the center (red, blue, green, yellow) with Chinese characters and "Koon Nam Wah Bridal" / "Star Seafood Roast Goose" text, a dark night sky gap at top center, a dense crowd in the lower third, buildings tightly packed on both sides in warm red light, deep shadows, bright saturated neon highlights, sharp focus, eye-level 35mm lens. The key improvements came from: (1) fixing the medium to read as a photograph (not a collage), (2) describing the sign stack layout precisely, (3) adding the dark sky gap at top, and (4) specifying the warm pink-red/magenta light cast. Final score: 85.6/100.

## Every round

The best score so far, round after round:

![The best render after each gain](progression.gif)

| Round | What was tried | Model | Renders | Best of the round | Best so far | The agent's reason |
|---|---|---|---|---|---|---|
| 1 | the vision model's four first drafts | Krea 2 Turbo | 8 | 79.5 | 79.5 | Testing the vision model's first drafts exactly as written — a night street in a dense Asian city with neon signs (Koon Nam Wah Bridal, Chinese characters), crowds of pedestrians, eye-level shot, high-contrast saturated colors. |
| 2 | the agent's own prompts | Krea 2 Turbo | 6 | 79.7 | 79.7 | My own drafts: a realistic eye-level night photograph, stacked neon signs down the center, dense crowd crossing the lower third, warm red glow, high-contrast saturated colors. Fixing the medium (not a collage) and the composition. |
| 3 | the best prompt on other models | MiniMax-H3-Image, FLUX 3 Image Klein, MOSS-Image | 6 | 80.9 | 80.9 | Best prompt so far (attempt 14). Trying it on three models that suit realistic dense scenes with text: minimax_h3_image, flux3_klein, and moss_image. |
| 4 | the agent's own prompts | FLUX 3 Image Klein | 4 | 81.0 | 81.0 | Building on the best prompt (attempt 18). Critique wants higher contrast, deeper shadows, and a slightly less saturated red. Adjusting the prompt and trying on flux3_klein (current best) and krea2_turbo. |
| 5 | new seeds of the best prompt | FLUX 3 Image Klein | 4 | 81.9 | 81.9 | Seed test of attempt 22: same prompt and settings, seed 611035. |
| 6 | the agent's own prompts | FLUX 3 Image Klein | 4 | 83.4 | 83.4 | Refining the best prompt: add a dark night-sky gap in the top-center between the buildings, and a slightly tighter sign stack so the render isn't as packed with signs as attempt 28. |
| 7 | new seeds of the best prompt | FLUX 3 Image Klein | 4 | 82.7 | 83.4 | Seed test of attempt 31: same prompt and settings, seed 718670. |
| 8 | the agent's own prompts | FLUX 3 Image Klein | 1 | 83.3 | 83.4 | Refining best prompt: adding a pink/magenta cast to match the reference's center tone (layout hint said reference is pink where render is orange). |
| 9 | the agent's own prompts | FLUX 3 Image Klein | 4 | 83.7 | 83.7 | Two more variants: one emphasizing the dark sky gap more strongly, and one with a slightly different sign arrangement to better match the reference's layout. |
| 10 | a fresh look from the vision model | FLUX 3 Image Klein | 4 | 85.6 | 85.6 | Plateau detected — rendering the vision model's fresh look prompts to break through. |

## The report

Each run writes this page and updates it after every render. In the real page you can wipe between the reference and
the match, click any render to see it full size, and read the reason for each round. (The benchmark gave the image a
neutral file name; the picture below shows the report under a plain name.)

![The report of this run](report.jpg)

Reference image: "Hong Kong night street 2" by Wilfredo Rodríguez (Wilfredor), CC0, from [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Hong_Kong_night_street_2.jpg).
