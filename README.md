<p align="center">
  <img src="docs/img/hero.jpg" alt="Look Matcher. Drop an image. Get the prompt and the model that give you the closest result. Four reference images, each next to the closest match the agent found: a landscape photo (84.3 out of 100, Krea 2 Turbo), a cartoon (81.9, Krea 2 Turbo), a watercolor (80.8, Krea 2 Turbo) and a night street photo (85.6, FLUX 3 Image Klein)" width="100%">
</p>

<p align="center">
  <b><a href="docs/brief/Look-Matcher-brief.pdf">One-page brief</a></b> ·
  <b><a href="#install">Install</a></b> ·
  <b><a href="#what-happens-in-a-run">How a run works</a></b> ·
  <b><a href="#results-so-far">Results</a></b> ·
  <b><a href="samples/night_street">A real run</a></b> ·
  <b><a href="#check-it-without-a-gpu">Check it without a GPU</a></b>
</p>

<p align="center">
  <a href="https://github.com/MidJourneyMan/Look-Matcher/actions/workflows/selftest.yml"><img alt="Self-test" src="https://github.com/MidJourneyMan/Look-Matcher/actions/workflows/selftest.yml/badge.svg"></a>
</p>

You give it any image: a photo, a painting, a poster, pixel art, an odd AI picture. The agent generates, compares
and adjusts on its own until it recreates the look, then hands you the exact recipe: prompt, model, settings and a
ready-to-load ComfyUI workflow. Above: four references, each next to the best match of its run, with its score.

Look Matcher is a set of tools and a skill for **Perplexity Portable Computer** running in Local mode
(PPLX 27B). PPLX 27B makes every decision: what to write in the prompt, what to change each round, when
to try new seeds or different ideas, and when to stop. The tools do the rendering, the measuring and the
record keeping. Everything runs on your own PC: no cloud model or online service is used.

Built for the Dell Pro Precision Ambassador Hackathon "Build with Perplexity", on a Dell Pro Max T2
with an NVIDIA RTX PRO 6000 (96 GB).

<p align="center">
  <img src="docs/brief/img/report_top.jpg" alt="The report of a run on an 1890s poster: the reference on the left, the best match on the right, score 79.0" width="85%">
</p>
<p align="center"><sub>What you get: a report you can watch while the agent works. Here an 1890s poster, 79.0 after 106 renders;
PPLX 27B tested four models and kept MOSS-Image.</sub></p>

> [!NOTE]
> Look Matcher is a community project, built for the *Dell Pro Precision Ambassador Hackathon: Build with Perplexity*.
> It is not an official product of Dell Technologies, NVIDIA or Perplexity, and none of them endorse or support it.

## Who it is for

You find an image whose look you love. Recreating it means guessing the words, the model and the settings, then
trying again for hours; each image model reads a prompt its own way. Most people try one model, change a few words,
and give up.

Look Matcher is for artists, designers and creators who want to reuse a look, or to learn which prompt and which
model make it, without uploading their images anywhere.

## Everything runs on your PC

<p align="center">
  <img src="docs/img/perplexity_local.png" alt="Perplexity Portable Computer during a run: a local agent on PPLX 27B calls the look-matcher tools, reads the scores and explains each next step. At the bottom: You're working locally" width="70%">
</p>
<p align="center"><sub>Perplexity Portable Computer during a run on a 3D render. PPLX 27B, running locally, calls the tools,
reads the scores and decides each next step.</sub></p>

Measured over the 45 benchmark runs described in [Results so far](#results-so-far), on a Dell Pro Max T2 with one
NVIDIA RTX PRO 6000 (96 GB):

| | |
|---|---|
| **The agent** | PPLX 27B in Perplexity Portable Computer, Local mode. It made 1,052 tool calls: 23 per run at the median (10 to 42) |
| **Image models** | Six, in ComfyUI on the same GPU. 4,208 renders: 94 per run at the median |
| **Vision model** | Qwen4 35B-A3B in llama.cpp on the same GPU. It reads the reference, writes drafts and describes what differs in a render |
| **Scores** | SigLIP 2 and DINOv2 on the same GPU, loaded from files on the PC |
| **GPU memory** | About 86 GB of the 96 GB at the peak of a run, with all of the above loaded together |
| **Time** | 15 minutes per run at the median. About 88% of it goes to rendering, scoring and looking; the rest is PPLX 27B reading the results and deciding |
| **Sent off the PC** | Nothing by Look Matcher: its code only talks to ComfyUI and llama.cpp on the PC itself (127.0.0.1). The models are downloaded once, at install |

## What happens in a run

1. **Read the reference.** A local vision model (Qwen4 35B-A3B in llama.cpp) describes the image:
   subject, medium, light, camera, palette, texture and layout, plus a first prompt. The scoring model
   gives a second opinion on the medium. The agent opens the image itself and corrects both.
2. **First drafts from two writers.** The vision model, looking at the image, writes the scene four times:
   the two likeliest media (for example ink comic and digital painting), each described twice in different
   words. All four are rendered exactly as written, each on two seeds. Then the agent writes two or three
   drafts of its own. The first idea decides a lot, and in tests each writer won on about half of the images,
   so the run starts from the best of both. After every render the agent is told which medium the render
   reads as.
3. **Rounds.** Each render is scored against the reference and gets a written critique of the
   differences. The agent changes one or two things aimed at the biggest gap, always building on the
   best attempt so far. It tries its best prompt on other models, each on two seeds, and the tools tell it
   which model is ahead on the average of its seeds: one high render is often seed luck. When the layout is
   off, it re-renders the best prompt with new seeds. No render is made twice: a prompt sent again gets new
   seeds. When a render shows something the reference does not have (a hood, a crow),
   the vision model checks it and the agent is told to take out the words that bring it.
4. **A fresh look when it is stuck.** Left alone, an agent keeps rewriting its own prompt. So when the score
   stops rising, the vision model compares the best render with the reference and writes new prompts that
   correct the best one. Below a score of 80 it also writes some from scratch: a run can lock onto a wrong
   description, and a fresh one sometimes wins by far. The agent tests them all at once and builds on the best.
5. **Stop and hand back the recipe.** After at least 5 rounds, the run stops when the score reaches 85,
   when 6 rounds bring no new best and the fresh looks have not helped, or at 25 rounds or
   45 minutes. From a best of 80, the agent may also stop after 3 rounds without a gain. It writes, in plain
   words, what made the difference.

Each run gets its own folder in `runs/`: the reference, every render, the scores, the agent's reasoning
for every change, a live HTML report and the final recipe.

## The score

Every render gets a total from 0 to 100 and four parts, so the agent knows what to fix:

| Part | What it measures | How |
|---|---|---|
| content | what is shown | SigLIP 2 image embeddings |
| style | medium, texture, rendering | DINOv2 image embeddings, plus a medium check: SigLIP 2 rates both images against 22 media (photo, oil painting, ink comic, pixel art...) |
| color | palette and light/dark balance | full color histograms (Lab) and the lightness histogram, each read twice: every pixel counted, and with big flat areas capped. The lower reading counts, so a plain background that matches cannot hide a subject whose colors are wrong |
| composition | what is where in the frame | DINOv2 features of each cell of a 4 x 4 grid |

How to read the total, measured on 82 test images:
- two renders of the **same prompt with only the seed changed** score about **93** against each other,
  so 90 and above is as close as it gets;
- two **unrelated images** score about **15**;
- changing only the seed moves a score by about 2 points.

Each score also comes with a label in plain words, from "different" to "as close as a re-render of the
same prompt".

## Results so far

Full runs, with PPLX 27B driving all six image models, on 15 test images in 15 styles (photos,
paintings, prints, posters, pixel art, a 3D render, anime, and AI-made posters, line art and abstract
images). The whole set was run three times, so every image has three runs: twice with the same code, then
once more after two faults found in those runs were fixed (see below).

- The median best match scored 79.9, 80.0 and 79.5: "close, with small visible differences". The average was
  79.4, 79.5 and 79.8.
- In the first two sets, 12 of the 15 images scored 75 or more and the lowest scored 73. In the third set all
  15 did, and the lowest scored 76.6. Each time, 6 to 8 images scored 80 or more.
- Two runs reached the 85 target, both in the second set: a night street photo (85.6) and the 3D render (85.0).
- All six models won at least one run. Over the 45 runs: Krea 2 Turbo 29, MiniMax-H3 6, MOSS 5, Anima 2 (the
  pixel art), FLUX 3 Klein 2, Ideogram 4 1 (the 1890s poster).
- A run takes 15 minutes at the median (6 to 41) and about 95 renders. The longest runs are the ones that move
  to a slow model.
- The best prompt was written by the agent in 29 runs, by the vision model in a fresh look in 15, and was
  one of the vision model's first drafts in 1.
- Hardest so far: an etching, a painted figure and an anime image (73 to 78).

How far to trust these numbers:
- The average over the 15 images repeats well: 79.4, 79.5, then 79.8 after the fixes. The fixes did not move
  the average: 0.3 points is less than the average moves by itself.
- One run of one image does not repeat as well. Between its first two runs (same code), an image moved by 1.7
  points at the median, and two moved much more: the 3D render scored 78.0, then 85.0 (81.5 in the third set),
  and an AI poster 83.2, then 74.1 (79.4 in the third set). The seed alone moves a score by about 2 points.
- The two faults fixed before the third set. About 6% of the renders of the first two sets were exact copies:
  the agent sent the same prompt two or three times in one call, often to see more seeds, and got the same
  seeds. And two runs moved to another model because of one lucky render: the AI poster's second run and the
  3D render's first, the two big swings above. In the third set no render was a copy and no image scored below
  75. One set cannot prove that the fixes are the reason.
- The version before the four first drafts and the fresh look averaged 77.6 on the same images with the same
  scoring.
- Perplexity can remember earlier sessions. In the first set, the agent's own first draft for the landscape
  photo was the best prompt of an earlier session on that image. For the second and third sets, Perplexity's
  memory was turned off, and no run started from an earlier prompt.

An earlier, simpler test (Krea 2 Turbo only, about 5 minutes per image) on 82 images in 29 styles reached a
median of 77.

## Check it without a GPU

The full install downloads about 60 GB of models. To check the code itself, you need none of them: any Windows PC
with Python 3.11 or newer will do.

```bat
git clone https://github.com/MidJourneyMan/Look-Matcher "Look Matcher"
cd "Look Matcher"
python -m venv .venv
.venv\Scripts\pip install .
.venv\Scripts\python tests\selftest.py
```

The self-test runs 36 checks in about 5 seconds. The image models and the vision model are replaced by stand-ins
that return made-up renders and scores; everything else is the real code:

- **The color score**, on test pictures: a near copy scores high, and a matching background does not hide a subject
  of the wrong color.
- **The stop rules**: never before 5 rounds, at the target of 85, after a fresh look when the run is stuck, at 25 rounds.
- **The rounds**: no render is made twice, and one lucky render does not move the run to another model.
- **The ComfyUI graphs** of the six image models, built from the templates in `comfy_templates/`.
- **The end of a run**: the recipe, the ComfyUI workflow and the HTML report are written.
- **What Perplexity sees**: the 13 tools of the MCP server and the skill zip.

It does not test the image models, the vision model, the content and style scores (they need the scoring models)
or Perplexity itself. GitHub runs the same self-test on every push (the badge at the top).

## What you need

- Windows 11 and an NVIDIA GPU. With PPLX 27B, ComfyUI and the vision model all loaded, a run uses
  about 86 GB of GPU memory. The vision model alone needs 26 GB free.
- [Perplexity for Windows](https://www.perplexity.ai/) with Local mode and the PPLX 27B model.
- Python 3.11 or newer (3.12 tested) and [Git for Windows](https://git-scm.com/download/win).
- About 62 GB of disk space: the models, ComfyUI and two Python environments (measured on a fresh
  install).

## Install

In a terminal (cmd):

```bat
git clone https://github.com/MidJourneyMan/Look-Matcher "Look Matcher"
cd "Look Matcher"
install.bat
```

`install.bat` puts everything inside the Look Matcher folder:

| What | Where |
|---|---|
| Look Matcher, with PyTorch for CUDA | `.venv` |
| llama.cpp (Windows CUDA build) and the vision model, Qwen4 35B-A3B | `vendor\llama.cpp`, `models\qwen4` |
| ComfyUI, with its own Python environment | `vendor\ComfyUI` |
| The image models (Krea 2 Turbo by default, see below) | `vendor\ComfyUI\models` |
| The scoring models, SigLIP 2 and DINOv2 | `models\hf` |
| The skill file for Perplexity | `dist\look-matcher-skill.zip` |

The versions are the ones Look Matcher was tested with. Each step is skipped when it is already done,
so after a failed download, just run `install.bat` again. Downloads take a while: about 60 GB.

You do not start ComfyUI yourself: Look Matcher starts it in the background when a run needs it.
After the install, everything runs offline.

**Already have ComfyUI?** Before running `install.bat`, create a `config.local.toml` next to
`config.toml` with:

```toml
[comfyui]
path = "C:/path/to/your/ComfyUI"
```

The image model files then go into that ComfyUI's `models` folder, and Look Matcher starts that ComfyUI when
it is not running. With `install.bat --skip-comfyui`, nothing is added to ComfyUI and you start it
yourself.

All paths and settings are in [config.toml](config.toml). Put changes for your own PC in
`config.local.toml`, with the same keys; it is not committed.

## Image models

Look Matcher can use six local image models, and the agent picks per image: it tests its best prompt on the
models whose strengths fit the look, then keeps the winner. Only the models you install are offered to it.

| Model | Best for | Download |
|---|---|---|
| Krea 2 Turbo (default) | photos, 3D renders, painterly illustration | 19 GB |
| MiniMax-H3-Image | the widest range; flat graphics, dense scenes, text | 41 GB |
| Ideogram 4 | posters, typography, design, exact layouts | 31 GB |
| FLUX 3 Image Klein | photos, line art; the fastest | 11 GB |
| MOSS-Image | 2D and 3D illustration, posters with text | 13 GB |
| Anima | anime, manga, cel-shaded 2D | 5 GB |

In a test on six very different images (same description, best of two seeds), the averages were within three
points of each other, but each model won on different images: Ideogram 4 scored 80 on a vintage lithograph poster
where the others scored 62 to 67, FLUX 3 Klein led on neon line art, Krea 2 on a landscape photo.

Install more models with, for example, `install.bat --models all` or
`install.bat --models krea2_turbo ideogram4 moss_image`. FLUX 3 Image Klein is gated: first accept its license at
[black-forest-labs/flux-3-image-klein-comfy](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy)
and log in with `.venv\Scripts\hf auth login`. All six need ComfyUI 0.47 or newer.

## Connect it to Perplexity

1. **MCP server.** In Perplexity: Settings → MCP servers → Add server, Local (stdio). Command:
   `<Look Matcher folder>\.venv\Scripts\lookmatcher-mcp.exe`
   It should say "Connected" with 13 tools.
2. **Skill.** In Perplexity: Plugins → Add custom → Upload plugin or skill, and pick
   `dist\look-matcher-skill.zip` (the installer made it; `.venv\Scripts\lookmatcher skill` makes it again).
3. Use **Local mode** with **PPLX 27B**.

After you change the code or the settings, open the MCP server entry in Perplexity and save it again:
that restarts the tools.

## Use it

In Perplexity, paste an image, or give its path:

> Match the look of this image: C:\Users\me\Pictures\poster.png

That is all it needs. You can add a note in your own words ("it's a film photo", "keep the
colors") and the agent will use it. It never asks you for a prompt.

When it finishes, it tells you the best score, the prompt, the model and the settings, and what made
the difference. In the run's folder:
- `report.html`: the reference and the best match side by side, a before/after wipe, the score over
  the rounds, every attempt with the agent's reasoning, and the recipe;
- `recipe.json`: prompt, model, settings and LoRAs;
- `best.png` and `best_workflow_api.json`: the best render, and a ComfyUI workflow that makes it again.

The report opens in your browser when the run starts and fills in after every attempt, so you can
watch the agent work. [samples/night_street](samples/night_street) holds one finished run: the recipe, the workflow,
every round with the agent's reason, and a picture of the report. To turn that off, set `open_in_browser = false` in `config.toml`.

### Command line

The same tools work without Perplexity, for testing:

```bat
.venv\Scripts\lookmatcher start C:\path\to\image.png
.venv\Scripts\lookmatcher attempt "your prompt" --reasoning "first try"
.venv\Scripts\lookmatcher status
.venv\Scripts\lookmatcher finish "what made the difference"
.venv\Scripts\lookmatcher index C:\path\to\folder
```

`index` builds one page with the latest run of every image in a folder.

## Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| Perplexity does not show "Connected" with 13 tools | The path to the MCP server is wrong | Check the command: `<Look Matcher folder>\.venv\Scripts\lookmatcher-mcp.exe`, then save the entry again |
| `Not an image file: ...` | The path is not a full path, so Perplexity looked in its own workspace | Give the full path: `C:\...\image.png` |
| `ComfyUI is starting but not ready yet` | ComfyUI takes a while to start the first time | Wait a minute and ask the agent to continue. The log is `runs\comfyui.log` |
| `Model '...' is not installed in ComfyUI` | That model's files were not downloaded | `install.bat --models <name>` |
| `Only ... GB of GPU memory free; the vision model needs 26 GB` | Another program is using the GPU | Close it, then ask the agent to continue |
| `The vision model is still loading` | It takes about a minute the first time | Ask the agent to continue |
| A change to the code or the settings has no effect | Perplexity is still running the tools it started earlier | Open the MCP server entry in Perplexity and save it again |
| A download fails during the install | The connection dropped | Run `install.bat` again: finished steps are skipped |
| The agent starts from the prompt of an earlier session on the same image | Perplexity remembers earlier sessions | Turn off Perplexity's memory in its settings. The second and third benchmark sets were run with it off |

## Add an image model

The agent can use any model you set up. Copy a template in `comfy_templates/`, change the loader
nodes and default settings, and add a `[[models]]` block to `config.toml` with a short prompt-style
hint. LoRAs in the model's `lora_folder` (inside ComfyUI's `loras` folder) are offered to the agent.

## License

The code in this repository is under the [Apache License 2.0](LICENSE).

Model weights are not included and come under their own licenses: each image model (for example Krea 2,
under the Krea 2 Community License, see [krea/Krea-2-Turbo](https://huggingface.co/krea/Krea-2-Turbo); read
each model's page on Hugging Face before you use its images), Qwen4, SigLIP 2 and DINOv2.
llama.cpp and ComfyUI are separate projects with their own licenses.

The reference images shown in this README and in the brief are public domain or CC0.

Dell, Dell Pro Max and Dell Pro Precision are trademarks of Dell Inc. NVIDIA and RTX are trademarks of NVIDIA
Corporation. Perplexity is a trademark of Perplexity AI, Inc. All other names belong to their owners. This is an
independent project, not affiliated with or endorsed by any of them.
