"""Self-test: checks Look Matcher's own logic in a few seconds, on any computer.

No GPU, no ComfyUI, no Perplexity and no model download are needed: the image models and the vision model are
replaced by stand-ins that return made-up renders and scores. Everything else is the real code: the color score,
the stop rules, the rounds, the choice of the model, the ComfyUI graphs, the recipe, the report and the tool list.

Run it from the Look Matcher folder:   python tests/selftest.py
It writes only to a temporary folder and to dist/ (the skill zip). Exit code 0 when every check passes.
"""
import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anyio
import numpy as np
from PIL import Image

from lookmatcher import cli, comfy, config, mcp_server, report, runs, scoring, tools

TMP = Path(tempfile.mkdtemp(prefix="lookmatcher_selftest_"))
config.runs_dir = lambda: TMP
results = []


def check(ok, text):
    results.append(bool(ok))
    print(("  ok    " if ok else "  FAIL  ") + text)


def section(title):
    print("\n" + title)


def picture(name, background, subject, noise=0, size=384):
    """A test picture: a square subject on a background with a soft top-to-bottom shade."""
    a = np.zeros((size, size, 3), float)
    a[:] = background
    a[size // 4: 3 * size // 4, size // 4: 3 * size // 4] = subject
    a += np.linspace(-12, 12, size)[:, None, None]
    if noise:
        a += np.random.default_rng(1).normal(0, noise, a.shape)
    out = TMP / name
    Image.fromarray(np.clip(a, 0, 255).astype("uint8")).save(out)
    return out


def color(a, b):
    """The color part of the score, as scoring.compare computes it."""
    return 100 * (0.6 * scoring._palette_score(a, b)[0] + 0.4 * scoring._tone_score(a, b)[0])


# ---------------------------------------------------------------- 1. the color score (real code, no model needed)
section("1. Color score")
red = picture("red.png", (240, 240, 235), (200, 40, 40))
red_again = picture("red_again.png", (240, 240, 235), (196, 46, 44), noise=4)
blue = picture("blue.png", (240, 240, 235), (40, 60, 200))
dark = picture("dark.png", (30, 30, 40), (200, 40, 40))
check(color(red, red) > 99, f"a picture against itself scores {color(red, red):.0f}")
check(color(red, red_again) > color(red, blue) + 20,
      f"a near copy ({color(red, red_again):.0f}) scores well above a copy whose subject changed color ({color(red, blue):.0f})")
check(color(red, blue) < 60, f"a matching plain background does not hide a subject of the wrong color ({color(red, blue):.0f})")
check(color(red, dark) < 40, f"a light picture against a dark one scores low ({color(red, dark):.0f})")
check(sum(scoring.WEIGHTS.values()) == 1 and set(scoring.WEIGHTS) == {"content", "style", "color", "composition"},
      f"the four parts of the total add up to 100%: {scoring.WEIGHTS}")
check([scoring.verdict(x) for x in (93, 86, 80, 10)] == ["as close as a re-render of the same prompt", "very close",
                                                          "close, with small visible differences", "different"],
      "scores are labeled in plain words")
w, h = runs.render_size(1280, 853)
check(w % 64 == 0 and h % 64 == 0 and abs(w / h - 1280 / 853) < 0.06 and 0.9e6 < w * h < 1.2e6,
      f"a 1280 x 853 reference is rendered at {w} x {h}: same shape, about 1 megapixel")

# ---------------------------------------------------------------- stand-ins for what needs the GPU
# ComfyUI is not started and no file is looked up; the graphs are still built by the real code from the real templates.
comfy.ensure_running = lambda *a, **k: None
comfy._resolve = lambda node, field, wanted: wanted
comfy.missing_files = lambda model: []
comfy.submit = lambda graph: "self-test"
comfy.wait = lambda prompt_id, seconds: {"state": "done", "image": None}
tools._critique = lambda run, item: None      # the written critique comes from the vision model
tools._show = lambda path: None               # do not open the report in a browser
tools._tip = lambda run, prog: None

SCORES, used = {}, {}


def fake_score(run, item, st):
    """In place of a render and its score: a small picture, and the next number planned for this model and prompt."""
    key = (item["model"], item["settings"]["prompt"])
    k = used[key] = used.get(key, -1) + 1
    row = SCORES.get(key, [])
    t = row[k] if k < len(row) else 69.0 + (k % 3)
    out = runs.path(run, "renders", f"{item['n']:02d}_{item['model']}.png")
    shade = int(40 + 2 * t)
    Image.fromarray(np.clip(np.full((160, 128, 3), (shade, 120, 200 - shade), float)
                            + np.linspace(-20, 20, 160)[:, None, None], 0, 255).astype("uint8")).save(out)
    item["image"] = f"renders/{out.name}"
    item["scores"] = {"total": t, "verdict": scoring.verdict(t), "content": t, "style": t, "color": t, "composition": t,
                      "details": {}, "layout_hints": []}
    item["state"] = "done"
    runs.update_attempt(run, item)


tools._score = fake_score


def new_run(name):
    ref = TMP / f"{name}.png"
    Image.open(red).resize((640, 800)).save(ref)
    return runs.create(str(ref))


# ---------------------------------------------------------------- 2. the stop rules (real code)
section("2. Stop rules")
lim = config.load()["match"]


def play(name, totals, looks=False):
    """A run whose rounds score `totals`, one after the other. Returns the run and where it stands after each round."""
    run = new_run(name)
    seen = []
    for i, t in enumerate(totals):
        runs.add_attempt(run, {"model": "krea2_turbo", "settings": {"prompt": f"p{i}", "seed": 42}, "batch": f"b{i}",
                               "scores": {"total": float(t)}})
        p = runs.progress(run)
        if looks and p["fresh_look_due"]:
            run.setdefault("fresh_looks", []).append({"round": p["rounds_done"], "attempt": 1, "prompts": []})
            runs.save(run)
        seen.append(p)
    return run, seen


_, s = play("early", [90] * (lim["min_rounds"] - 1))
check(s[-1]["should_stop"] is None, f"a run never stops before {lim['min_rounds']} rounds, even at a score of 90")
_, s = play("target", [60, 70, 75, 80, lim["target_score"] + 1])
check((s[-1]["should_stop"] or "").startswith("target score"), f"it stops when the score reaches {lim['target_score']}")
flat = [60, 64, 68, 72] + [72] * 20
run, s = play("stuck", flat, looks=True)
first_look = next((i + 1 for i, p in enumerate(s) if p["fresh_look_due"]), None)
stop_at = next((i + 1 for i, p in enumerate(s) if p["should_stop"]), None)
given = len(runs.load(run["id"]).get("fresh_looks", []))
check(first_look is not None and first_look < stop_at, f"a stuck run gets a fresh look (round {first_look}) before it is stopped")
check(s[stop_at - 1]["should_stop"].startswith("no new best score") and 1 <= given <= 2 * lim["fresh_looks"],
      f"it stops at round {stop_at}: no new best in {lim['stall_rounds']} rounds, after {given} fresh looks")
_, s = play("slow", [40 + i for i in range(lim["max_rounds"])])
check((s[-1]["should_stop"] or "").startswith("round limit") and s[-2]["should_stop"] is None,
      f"a run that keeps gaining slowly stops at the limit of {lim['max_rounds']} rounds")

# ---------------------------------------------------------------- 3. rounds, with made-up renders
section("3. Rounds: no render made twice, the model chosen on the average of its seeds")
D1, D2, P3 = ("draft one of the poster " * 3).strip(), ("draft two of the poster " * 3).strip(), ("my rewrite of the poster " * 3).strip()
# One lucky render on another model (74.1) while its other seeds score lower: numbers taken from a real run.
SCORES.update({("krea2_turbo", D1): [67.7, 70.0], ("krea2_turbo", D2): [71.1, 73.3],
               ("minimax_h3_image", D2): [68.4, 74.1, 67.8, 70.8, 69.6, 65.4, 66.0],
               ("anima", D2): [66.6, 64.7], ("moss_image", D2): [72.1, 70.3]})
rid = new_run("poster")["id"]
all_attempts = lambda: runs.attempts(runs.load(rid))

r = tools.try_variants(rid, [D1, D2], "two drafts")
a = all_attempts()
check(len(a) == 4 and {x["model"] for x in a} == {"krea2_turbo"}, "two prompts are each rendered on two seeds, on the default model")
check(all(x["graph"] and x["settings"]["prompt"] in json.dumps(x["graph"]) for x in a), "each render keeps its full ComfyUI graph")

r = tools.try_variants(rid, [D2], "the best draft on three other models", models=["minimax_h3_image", "anima", "moss_image"])
check("Stay on krea2_turbo" in r["result"] and "seed luck" in r["result"],
      "one high render on another model (74.1, its other seed 68.4) does not move the run to that model")
check(runs.best(runs.load(rid))["model"] == "minimax_h3_image" and runs.lead(runs.load(rid))["model"] == "krea2_turbo"
      and "keep_model" in r["best_of_batch"], "that render stays the best result, and the agent is told to keep working on Krea")

n0 = len(all_attempts())
r = tools.try_variants(rid, [P3, P3], "one new prompt, sent twice")
new = all_attempts()[n0:]
check(len(new) == 4 and len({x["settings"]["seed"] for x in new}) == 4 and r.get("note", "").startswith("1 of"),
      "the same prompt sent twice gives four different seeds, and the answer says so")
tools.try_variants(rid, [P3, P3, P3], "the same prompt three more times")
keys = [json.dumps([x["model"], x["settings"], x.get("loras")], sort_keys=True) for x in all_attempts()]
check(len(keys) == len(set(keys)), f"no render was made twice among the run's {len(keys)}")

r = tools.try_seeds(rid, 5, 6)
check("owes much to its seed" in r["result"], "new seeds of the 74.1 render score lower, and the answer says it owed much to its seed")

run = runs.load(rid)
run["fresh_looks"] = [{"round": runs.progress(run)["rounds_done"], "attempt": 6,
                       "prompts": ["fresh look one " * 4, "fresh look two " * 4], "corrected": 2}]
runs.save(run)
n0 = len(all_attempts())
tools.try_drafts(rid, "the fresh look")
new = all_attempts()[n0:]
check(len(new) == 4 and {x["model"] for x in new} == {"krea2_turbo"}, "a fresh look is rendered on the model that is ahead on average")

# ---------------------------------------------------------------- 4. the ComfyUI graphs (real templates)
section("4. ComfyUI graphs for the six image models")
for model, m in config.models().items():
    graph, values = comfy.build_graph(model, {"prompt": "a red boat on a lake", "seed": 7, "width": 1024, "height": 768})
    text = json.dumps(graph)
    files = comfy.load_template(model)["files"]
    ok = "a red boat on a lake" in text and any(7 in n["inputs"].values() for n in graph.values()) and files
    check(ok, f"{m['label']}: the prompt and the seed are in the graph ({len(graph)} nodes, {len(files)} model files named)")
caption = comfy.ideogram_caption("a red boat on a lake", 1024, 768)
check(isinstance(json.loads(caption), dict), "Ideogram 4 gets its prompt as a JSON caption")

# ---------------------------------------------------------------- 5. the end of a run
section("5. Finish: recipe, workflow and report")
G = "a good prompt for the finish test"
SCORES[("krea2_turbo", G)] = [86.0, 84.0]
rid2 = new_run("finish")["id"]
for i in range(lim["min_rounds"] - 1):
    tools.try_variants(rid2, [f"finish test, round {i + 1}, first wording", f"finish test, round {i + 1}, second wording"], f"round {i + 1}")
try:
    tools.finish(rid2, "too early")
    check(False, "finish is refused while the run may still gain")
except runs.RunError:
    check(True, "finish is refused while the run may still gain")
tools.try_variants(rid2, [G, "another wording that scores lower"], "the round that reaches the target")
out = tools.finish(rid2, "The medium named first made the difference.")
d = TMP / rid2
recipe = json.loads((d / "recipe.json").read_text(encoding="utf-8"))
check(recipe["settings"]["prompt"] == G and recipe["model"] == "krea2_turbo" and recipe["score"] == 86.0 and recipe["files"],
      "recipe.json holds the best prompt, the model, the settings and the model files")
workflow = json.loads((d / "best_workflow_api.json").read_text(encoding="utf-8"))
check(G in json.dumps(workflow) and (d / "best.png").is_file(), "the ComfyUI workflow and the best picture are written")
page = (d / "report.html").read_text(encoding="utf-8")
check("86.0" in page and "The medium named first made the difference." in page and len(page) > 5000,
      f"report.html is built ({len(page) // 1000} KB) and shows the score and what made the difference")
check(runs.load(rid2)["status"] == "done", "the run is marked as done")

# ---------------------------------------------------------------- 6. what Perplexity sees
section("6. The tools and the skill for Perplexity")
names = [t.name for t in anyio.run(mcp_server.server.list_tools)]
check(len(names) == 13 and {"start_match", "try_drafts", "try_variants", "try_seeds", "attempt", "finish"} <= set(names),
      f"the MCP server offers {len(names)} tools: {', '.join(names)}")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
check(f"{len(names)} tools" in readme, f"the README gives the same number of tools ({len(names)})")
skill = (ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
check(all(n in skill for n in ("start_match", "try_drafts", "try_variants", "try_seeds", "finish")), "the skill names the tools of a run")
z = zipfile.ZipFile(cli.make_skill_zip())
check(z.namelist() == ["look-matcher/SKILL.md"], "the skill zip for Perplexity is built with the layout Perplexity expects")

failed = results.count(False)
print(f"\n{len(results) - failed} of {len(results)} checks passed" + ("" if not failed else f", {failed} FAILED"))
sys.exit(1 if failed else 0)
