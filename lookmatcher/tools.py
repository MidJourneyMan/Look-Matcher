"""The operations behind the MCP tools and the command line. Each one returns a plain dict."""
import json
import random
import re
import shutil
import time

from . import comfy, config, report, runs, scoring, vision


def _wait():
    return config.load()["comfyui"]["wait_seconds"]


def list_models():
    """The image models the agent may use, their prompt style, defaults and LoRAs."""
    out, unavailable = [], []
    for m in config.models().values():
        try:
            if comfy.missing_files(m["name"]):
                unavailable.append(m["name"])
                continue
        except comfy.ComfyError:
            pass  # ComfyUI not running: list everything
        tpl = comfy.load_template(m["name"])
        try:
            loras = comfy.loras(m["lora_folder"]) if m.get("lora_folder") else []
        except comfy.ComfyError:
            loras = []
        out.append({"model": m["name"], "label": m["label"], "best_for": m.get("best_for", ""),
                    "prompt_style": m.get("prompt_style", ""),
                    "defaults": tpl["defaults"], "loras": loras})
    res = {"models": out, "comfyui_running": comfy.running()}
    if unavailable:
        res["not_installed"] = unavailable
    return res


def start_match(image, note=None):
    """Start a run for one reference image. Reads its size and colors; describes it if the vision model is up."""
    run = runs.create(image, note)
    try:  # give ComfyUI a head start while the reference is read
        comfy.ensure_running(wait_seconds=0)
    except comfy.ComfyError:
        pass
    ref = runs.path(run, "reference.png")
    pal, _, _ = scoring.palette(ref)
    run["palette"] = pal
    runs.save(run)
    out = {"run_id": run["id"], "reference": str(ref), "render_size": run["render_size"], "palette": pal,
           "limits": run["limits"], "models": [m["name"] for m in config.models().values()]}
    out["medium_guess"] = [f"{m} ({pct}%)" for m, pct in scoring.medium_guess(ref)]
    out["next_step"] = ("The first idea decides the whole run, and the medium most of all: call try_variants(run_id, "
                        "prompts, reasoning) with 3 first drafts that each open with a different medium. Use the "
                        f"scoring model's guesses ({'; '.join(out['medium_guess'])}) and the description's medium; "
                        "they can disagree, so test them rather than pick one. Keep the subject and layout the same "
                        "in all three.")
    out.update(analyze_reference(run["id"]))  # the description and, with it, the first drafts and their next_step
    if out.get("analysis") is None and config.load()["match"].get("vision_drafts"):
        out["next_step"] = ("The vision model is still loading. Call analyze_reference(run_id) again in a minute: it "
                            "returns the description and the first drafts to render.")
    out["report"] = _report(run)
    _show(out["report"])
    return out


FRESH_START = ("Start this way even if you remember this image from an earlier session: an old prompt holds "
               "the run where the old run got stuck.")


def _drafts_tried(run, items=None):
    """The attempts made with one of the run's first drafts exactly as written (a model's prompt prefix aside)."""
    drafts = set(run.get("first_drafts") or [])

    def plain(a):
        p = a["settings"]["prompt"]
        pre = config.models().get(a["model"], {}).get("prompt_prefix", "")
        return p[len(pre):] if pre and p.startswith(pre) else p
    return [a for a in (runs.attempts(run) if items is None else items) if plain(a) in drafts]


def _first_drafts(ref, media):
    """First drafts from the vision model: the two likeliest media, each described twice in different words.
    Two calls at a high temperature, so the descriptions really differ (at a low one, the drafts of a call are the
    same text under different openings). Measured on 15 images, one model, two seeds: the best render of these
    four scores 4.5 points above the best of three low-temperature drafts (better on 12 images), and the third
    medium guess almost never wins."""
    calls = []
    for _ in range(2):
        try:
            d = vision.drafts(ref, media, temperature=0.9)
        except Exception:
            continue
        if d:
            calls.append(d)
    if len(calls) == 1:
        return calls[0]
    out = []
    for k in range(2):  # medium 1 from both calls, then medium 2 from both
        for d in calls:
            if k < len(d) and d[k] not in out:
                out.append(d[k])
    return out


def analyze_reference(run_id):
    """The vision model's description of the reference's look (saved in the run)."""
    run = runs.load(run_id)
    f = runs.path(run, "analysis.json")
    if f.exists():
        return _with_drafts(run, {"analysis": json.loads(f.read_text(encoding="utf-8"))})
    state = vision.start(wait_seconds=45)
    if state != "ready":
        return {"analysis": None, "note": "The vision model is loading. Call analyze_reference again in a minute."}
    a = vision.describe(runs.path(run, "reference.png"))
    f.write_text(json.dumps(a, indent=2), encoding="utf-8")
    runs.touch(run)
    return _with_drafts(run, {"analysis": a})


def _with_drafts(run, out):
    """Adds the first drafts, and what to do with them, to an answer that describes the reference, as long as
    the run has no attempt. Written once and kept in the run: asking again returns the same drafts."""
    if not config.load()["match"].get("vision_drafts") or runs.attempts(run):
        return out
    d = run.get("first_drafts")
    if not d:
        ref = runs.path(run, "reference.png")
        d = _first_drafts(ref, [m for m, _ in scoring.medium_guess(ref)])
        if len(d) < 2:
            return out
        run["first_drafts"] = d
        runs.save(run)
    out["first_drafts"] = d
    out["next_step"] = (f"first_drafts holds {len(d)} prompts written by the vision model while looking at the "
                        "image: the likeliest media, each described in different words. Call try_drafts(run_id, "
                        "reasoning) now: it renders all of them exactly as written (their differences are the "
                        "point). After that round you add drafts of your own. " + FRESH_START)
    return out


def _settings(run, model, prompt, seed, width, height, steps, cfg, sampler, scheduler):
    if model not in config.models():
        raise runs.RunError(f"Unknown model '{model}'. Use one of: {', '.join(config.models())}.")
    try:
        missing = comfy.missing_files(model)
    except comfy.ComfyError:
        missing = []
    if missing:
        raise runs.RunError(f"Model '{model}' is not installed in ComfyUI (missing: {', '.join(missing)}). "
                            "Call list_models for the ones that are.")
    if not prompt or not prompt.strip():
        raise runs.RunError("The prompt is empty.")
    m = config.models()[model]
    w, h = runs.render_size(*run["reference_size"], m.get("megapixels", 1.0), m.get("multiple", 64))
    return {"prompt": prompt.strip(), "seed": run["seed"] if seed is None else int(seed),
            "width": int(width or w), "height": int(height or h),
            "steps": steps, "cfg": cfg, "sampler": sampler, "scheduler": scheduler}


def _open_run(run_id):
    """The run, if more attempts are allowed."""
    run = runs.load(run_id)
    if run["status"] == "done":
        raise runs.RunError("This run is finished. Start a new one.")
    stop = runs.progress(run)["should_stop"]
    if stop:
        raise runs.RunError(f"Stop rule met: {stop}. Do not make more attempts: call finish(run_id, summary) now.")
    return run


def attempt(run_id, model, prompt, reasoning, seed=None, width=None, height=None, steps=None, cfg=None,
            sampler=None, scheduler=None, loras=None):
    """Render one attempt, score it against the reference, get the critique, log it with the reasoning."""
    run = _open_run(run_id)
    settings = _settings(run, model, prompt, seed, width, height, steps, cfg, sampler, scheduler)
    loras = loras or []
    graph, values = comfy.build_graph(model, settings, loras)
    prompt_id = comfy.submit(graph)
    item = runs.add_attempt(run, {
        "time": time.time(), "model": model, "settings": values, "loras": loras,
        "reasoning": reasoning or "", "prompt_id": prompt_id, "graph": graph, "state": "rendering"})
    runs.touch(run)
    return _finish_attempt(run, item, _wait())


def check_attempt(run_id, n=None):
    """Result of an attempt that was still rendering (the last one if n is not given)."""
    run = runs.load(run_id)
    items = runs.attempts(run)
    if not items:
        raise runs.RunError("No attempt yet.")
    item = items[int(n) - 1] if n else items[-1]
    if item.get("state") == "done":
        return _summary(run, item)
    return _finish_attempt(run, item, _wait())


def _finish_attempt(run, item, wait_seconds):
    st = comfy.wait(item["prompt_id"], wait_seconds)
    if st["state"] == "waiting":
        return {"attempt": item["n"], "state": "rendering",
                "note": "Still rendering in ComfyUI. Call check_attempt to get the result."}
    if st["state"] == "error":
        item["state"] = "failed"
        item["error"] = st["message"]
        runs.update_attempt(run, item)
        return {"attempt": item["n"], "state": "failed", "error": st["message"]}
    _score(run, item, st)
    if item["state"] != "done":
        _report(run)
        return {"attempt": item["n"], "state": "failed", "error": item["error"]}
    _critique(run, item)
    runs.touch(run)
    _report(run)
    return _summary(run, item)


def _score(run, item, st):
    """Save a finished render and score it (no critique)."""
    out = runs.path(run, "renders", f"{item['n']:02d}_{item['model']}.png")
    out.write_bytes(comfy.fetch(st["image"]))
    item["image"] = f"renders/{out.name}"
    if _blank(out):
        # Ideogram 4 answers a blocked prompt with a plain gray picture ("Image blocked by safety filter").
        item["state"] = "failed"
        item["error"] = ("The image model returned a blank gray picture: its safety filter blocked the prompt. "
                         "Reword it (for Ideogram 4, a JSON caption is blocked far less often than plain text).")
        runs.update_attempt(run, item)
        return
    item["scores"] = scoring.compare(runs.path(run, "reference.png"), out)
    item["state"] = "done"
    runs.update_attempt(run, item)


def _blank(path):
    """True for an (almost) single-color picture, like Ideogram's gray 'Image blocked by safety filter'
    placeholder: nearly every pixel is within a few levels of the same gray (the small caption aside)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(path).convert("L").resize((128, 128)), dtype=np.float32)
    return float((np.abs(a - np.median(a)) < 8).mean()) > 0.93


def _critique(run, item):
    ref = runs.path(run, "reference.png")
    try:
        if vision.start(wait_seconds=30) == "ready":
            item["critique"] = vision.critique(ref, runs.path(run, item["image"]))
        else:
            item["critique"] = None
    except vision.VisionError as e:
        item["critique"] = {"text": f"(no critique: {e})"}
    runs.update_attempt(run, item)


# ---------- batches: several renders in one call, counted as one round ----------

def _same(model, settings, loras):
    """What makes two renders the same picture."""
    return json.dumps([model, settings, loras or []], sort_keys=True)


def _batch(run, specs, budget=80):
    """Render every spec (a dict of attempt arguments), score them all, critique only the best one.
    No render is made twice: a spec that repeats a render of this run (same model, prompt, seed and settings)
    gets a new seed. The agent sends its best prompt again to see more seeds, or one prompt two or three times in
    a call; in the benchmark 162 of 2,840 renders were such copies, 80 of 158 in one run.
    Returns the attempts, the best one, a table of all, and a note for the agent when seeds were changed."""
    batch = f"b{len(runs.attempts(run)) + 1}"
    seen = {_same(a["model"], a["settings"], a.get("loras")) for a in runs.attempts(run)}
    rng = random.Random(f"{run['id']} {len(seen)}")
    items, changed = [], 0
    for sp in specs:
        loras, reasoning = sp.get("loras") or [], sp["reasoning"]
        settings = _settings(run, sp["model"], sp["prompt"], sp.get("seed"), sp.get("width"), sp.get("height"),
                             sp.get("steps"), sp.get("cfg"), sp.get("sampler"), sp.get("scheduler"))
        graph, values = comfy.build_graph(sp["model"], settings, loras)
        if _same(sp["model"], values, loras) in seen:
            changed += 1
            reasoning += " (new seed: this render was already made)"
            while _same(sp["model"], values, loras) in seen:
                settings["seed"] = rng.randrange(1, 2**31)
                graph, values = comfy.build_graph(sp["model"], settings, loras)
        seen.add(_same(sp["model"], values, loras))
        items.append(runs.add_attempt(run, {
            "time": time.time(), "model": sp["model"], "settings": values, "loras": loras,
            "reasoning": reasoning, "prompt_id": comfy.submit(graph), "graph": graph,
            "state": "rendering", "batch": batch}))
    runs.touch(run)
    end = time.time() + budget
    for item in items:
        st = comfy.wait(item["prompt_id"], max(1, end - time.time()))
        if st["state"] == "done":
            _score(run, item, st)
        elif st["state"] == "error":
            item["state"], item["error"] = "failed", st["message"]
            runs.update_attempt(run, item)
    done = [i for i in items if i.get("scores")]
    if not done:
        raise runs.RunError("No render of the batch finished in time. Call check_attempt for each one later.")
    top = max(done, key=lambda i: i["scores"]["total"])
    _critique(run, top)
    runs.touch(run)
    _report(run)
    table = []
    for i in items:
        row = {"attempt": i["n"], "seed": i["settings"].get("seed"), "state": i["state"]}
        if i.get("scores"):
            row.update({k: i["scores"][k] for k in ("total", "verdict", "content", "style", "color", "composition")})
            m = _medium_of(i)
            if m:
                row["reads_as"] = m
        table.append(row)
    note = None
    if changed:
        note = (f"{changed} of these renders already existed in this run (same prompt, model and seed). Each got a "
                "new seed instead of being made again: more seeds of that prompt, no copy. To see more seeds of "
                "the best prompt, call try_seeds; a round of try_variants can test 2 to 4 different prompts.")
    return items, top, table, note


def try_drafts(run_id, reasoning, model=None):
    """Render the prompts the vision model wrote, exactly as written, as one round: the fresh look that came with
    the last answer, else the run's first drafts. The agent has nothing to copy, so it cannot reword them: in the
    benchmark before this tool, it replaced every first draft with a prompt of its own."""
    run = _open_run(run_id)
    look = _pending_look(run, runs.progress(run))
    if look:
        prompts, what = look["prompts"], "A fresh look from the vision model"
        model = model or runs.lead(run)["model"]
    elif run.get("first_drafts") and not _drafts_tried(run):
        prompts, what = run["first_drafts"], "The vision model's first drafts"
        model = model or next(iter(config.models()))
    else:
        raise runs.RunError("No drafts are waiting to be tried. Write your own prompts and call try_variants.")
    if model not in config.models():
        raise runs.RunError(f"Unknown model: {model}. Call list_models for the names.")
    prefix = config.models()[model].get("prompt_prefix", "")
    if prefix:  # Anima wants its quality words first
        prompts = [p if p.lower().startswith(prefix.strip().lower()) else prefix + p for p in prompts]
    return try_variants(run["id"], prompts, f"{what}, as written. {reasoning or ''}".strip(), model=model)


def try_seeds(run_id, count=4, n=None):
    """Render the best attempt (or attempt n) again with new seeds. The seed decides much of the layout."""
    run = _open_run(run_id)
    base = runs.best(run) if n is None else next((a for a in runs.scored(run) if a["n"] == int(n)), None)
    if not base:
        raise runs.RunError("Make one attempt first (or give the number of a scored attempt).")
    used = {a["settings"].get("seed") for a in runs.attempts(run)}
    rng = random.Random(base["n"] * 1000 + len(used))
    seeds = []
    while len(seeds) < max(2, min(int(count or 4), 6)):
        x = rng.randrange(1, 1_000_000)
        if x not in used:
            used.add(x)
            seeds.append(x)
    bs = base["settings"]
    specs = [{"model": base["model"], "prompt": bs["prompt"], "seed": x, "width": bs.get("width"),
              "height": bs.get("height"), "steps": bs.get("steps"), "cfg": bs.get("cfg"),
              "sampler": bs.get("sampler"), "scheduler": bs.get("scheduler"), "loras": base.get("loras"),
              "reasoning": f"Seed test of attempt {base['n']}: same prompt and settings, seed {x}."} for x in seeds]
    items, top, table, note = _batch(run, specs)
    out = {"base": {"attempt": base["n"], "seed": bs.get("seed"), "total": base["scores"]["total"],
                    "composition": base["scores"]["composition"]}, "seeds": table}
    run = runs.load(run["id"])
    if top["scores"]["total"] > base["scores"]["total"]:
        run["seed"] = top["settings"]["seed"]
        runs.save(run)
        out["result"] = (f"Seed {run['seed']} beat seed {bs.get('seed')}: {top['scores']['total']} vs "
                         f"{base['scores']['total']}. It is now the run's seed: keep using it while you improve "
                         "the prompt (leave seed empty, or pass this one).")
    else:
        out["result"] = (f"No new seed beat seed {bs.get('seed')}: keep it. The layout gap is in the prompt: say "
                         "plainly what fills the frame, where (left, right, top, bottom) and how big, "
                         "and put that early in the prompt.")
        new = [i["scores"]["total"] for i in items if i.get("scores")]
        if base["scores"]["total"] - sum(new) / len(new) >= 2 * runs.LUCK:
            out["result"] += (f" The new seeds average {sum(new) / len(new):.1f}, well below attempt {base['n']}'s "
                              f"{base['scores']['total']}: that render owes much to its seed.")
    if note:
        out["note"] = note
    out["best_of_batch"] = _summary(run, top)
    return out


def try_variants(run_id, prompts, reasoning, model=None, seed=None, cfg=None, steps=None, loras=None, models=None):
    """Render 2-4 renders at once and compare them: different prompts on one model, or with `models`, one
    model per prompt (one prompt and 2-4 models: the same prompt on each model)."""
    run = _open_run(run_id)
    prompts = [p for p in (prompts or []) if p and p.strip()]
    models = [m for m in (models or []) if m]
    if models and len(prompts) == 1:
        prompts = prompts * len(models)
    if not 2 <= len(prompts) <= 4:
        raise runs.RunError("Give 2 to 4 prompts (or one prompt and 2 to 4 models).")
    if models and len(models) != len(prompts):
        raise runs.RunError("Give one model per prompt, or one prompt and 2 to 4 models.")
    base, before = runs.best(run), runs.lead(run)
    default = model or (before["model"] if before else next(iter(config.models())))
    specs = []
    for k, p in enumerate(prompts, 1):
        m = models[k - 1] if models else default
        bs = base["settings"] if base and base["model"] == m else {}
        specs.append({"model": m, "prompt": p, "seed": run["seed"] if seed is None else seed,
                      "cfg": bs.get("cfg") if cfg is None or models else cfg,
                      "steps": bs.get("steps") if steps is None or models else steps,
                      "sampler": bs.get("sampler"), "scheduler": bs.get("scheduler"),
                      "loras": (base.get("loras") if bs else []) if loras is None or models else loras,
                      "reasoning": f"Variant {k} of {len(prompts)}" + (f" ({m})" if models else "") + f". {reasoning}"})
    extra = max(1, int(config.load()["match"].get("seeds_per_variant", 1))) - 1
    if extra:  # each variant on more seeds: more evidence per decision, less luck
        rng = random.Random(run["seed"])
        specs = [x for sp in specs for x in [sp] + [
            dict(sp, seed=rng.randrange(1, 2**31), reasoning=sp["reasoning"] + f" (seed {k + 2})") for k in range(extra)]]
    items, top, table, note = _batch(run, specs, budget=80 * (extra + 1))
    for row, sp in zip(table, specs):
        row["model"] = sp["model"]
        row["prompt_start"] = sp["prompt"][:120]
    out = {"variants": table}
    if models:
        out["result"] = _model_result(run, items, before, base)
    if note:
        out["note"] = note
    out["best_of_batch"] = _summary(run, top)
    return out


def _model_result(run, items, before, best_before):
    """What a round on several models showed, in one line: which model is ahead on average over its seeds.
    `before`: the run's lead before the round. `best_before`: its best render before the round."""
    per = {}
    for i in items:
        if i.get("scores"):
            per.setdefault(i["model"], []).append(i["scores"]["total"])
    avg = {m: round(sum(v) / len(v), 1) for m, v in per.items()}
    now = runs.lead(run)
    if not before or now["model"] != before["model"]:
        was = f", against {before['average']} for the best prompt on {before['model']}" if before else ""
        return (f"{now['model']} is ahead on average: {now['average']} over its seeds{was}. "
                f"Continue on {now['model']}.")
    others = ", ".join(f"{m} {a}" for m, a in avg.items() if m != now["model"])
    text = (f"No other model is ahead on average: the best prompt on {now['model']} averages {now['average']} over "
            f"its seeds{'; here ' + others if others else ''}. Stay on {now['model']}.")
    top = max((i for i in items if i.get("scores")), key=lambda i: i["scores"]["total"])
    if top["model"] != now["model"] and (not best_before or top["scores"]["total"] > best_before["scores"]["total"]):
        text += (f" Attempt {top['n']} ({top['model']}, {top['scores']['total']}) is the highest single render so "
                 f"far and stays the best result, but {top['model']} averages only {avg[top['model']]}: one high "
                 "render is seed luck, not a better model.")
    return text


def _show(path):
    """Open the live report in the default browser, so the user can watch the run fill in."""
    if not path or not config.load().get("report", {}).get("open_in_browser", True):
        return
    try:
        import os
        os.startfile(path)
    except Exception:
        pass


def _report(run):
    """Rebuild the live report. A report problem never stops the run."""
    try:
        return report.build(run["id"])
    except Exception as e:  # noqa: BLE001
        (runs.path(run, "report_error.txt")).write_text(repr(e), encoding="utf-8")
        return None


def _summary(run, item):
    prev = [a for a in runs.scored(run) if a["n"] < item["n"]]
    best_before = max((a["scores"]["total"] for a in prev), default=None)
    c = item.get("critique") or {}
    keys = ("matches", "not in reference", "biggest gap", "changes", "subject", "medium", "lighting", "color",
            "camera", "layout", "texture")
    out = {
        "attempt": item["n"], "state": item["state"], "model": item["model"],
        "image": str(runs.path(run, item["image"])), "reference": str(runs.path(run, "reference.png")),
        "scores": item["scores"],
        "vs_best_before": None if best_before is None else round(item["scores"]["total"] - best_before, 1),
        "critique": {k: c[k] for k in keys if c.get(k)} or c.get("text"),
        "progress": runs.progress(run),
    }
    ref_m, ren_m = _media(item)
    if ref_m:
        out["medium"] = (f"The scoring model reads this render as {ren_m[0][0]} ({ren_m[0][1]}%), and the reference "
                         f"as {ref_m[0][0]} ({ref_m[0][1]}%), then {ref_m[1][0]} ({ref_m[1][1]}%).")
    _absent(run, _not_in_reference(item.get("critique")))
    seen_here = _check_render(run, item)
    flagged = _flagged(run, item["n"])
    extra = [x for x in _not_in_reference(item.get("critique")) if x in flagged]
    extra += [x for x in seen_here if x not in extra]
    if extra:
        out["not_in_reference"] = (f"This render shows {', '.join(extra)}; the reference has none (checked). Do not write "
                                   "'no ...': the image model has no negative prompt, and naming a thing can draw it. "
                                   "Describe what is there instead, early in the prompt (for example 'a bald, uncovered "
                                   "head'), and drop words that bring the thing along.")
    asked = _asked_for(run, item["settings"]["prompt"], flagged)
    if asked:
        out["remove_from_prompt"] = (f"Your prompt mentions {', '.join(asked)}, which the reference does not have "
                                     "(checked). Delete every mention, 'no ...' included.")
    if _mirrored(item):
        out["mirrored"] = (f"This render looks MIRRORED: flipped left to right, its layout matches the reference "
                           f"better (+{_mirrored(item):.0f} composition). What is on the left of the reference is on "
                           "the right here. Image models read 'his left hand' as the right of the picture: write "
                           "'on the left of the picture' or 'in the left third of the image' instead.")
    b = runs.best(run)
    if b and b["n"] != item["n"]:
        out["best_so_far"] = {"attempt": b["n"], "score": b["scores"]["total"], "prompt": b["settings"]["prompt"],
                              "note": "Build the next prompt on this one, not on the last attempt."}
    lead = runs.lead(run)
    if b and lead["model"] != b["model"]:
        out["keep_model"] = (f"Keep working on {lead['model']}: its best prompt averages {lead['average']} over its "
                             f"seeds. Attempt {b['n']} ({b['model']}, {b['scores']['total']}) stays the best result, "
                             "but one high render is often seed luck.")
    tip = _tip(run, out["progress"])
    if tip:
        out["tip"] = tip
        look = _pending_look(run, out["progress"])
        if look and "fresh_look.prompts" in tip:
            out["fresh_look"] = {"prompts": look["prompts"]}
    return out


def _media(item):
    """(reference media, render media): the top 3 [(medium, percent)] of each, or (None, None) for old scores."""
    d = (item or {}).get("scores", {}).get("details", {})
    return d.get("medium_reference"), d.get("medium_render")


def _not_in_reference(critique):
    """What the critique says the render has and the reference does not: ['hood', 'crow'] (lower case).
    Unchecked: the vision model sometimes lists things the reference does have (see _absent)."""
    if not isinstance(critique, dict):
        return []
    text = critique.get("not in reference", "").strip(" .\"'")
    if not text or text.lower().startswith(("none", "nothing", "no ")):
        return []
    out = []
    for x in re.split(r",|;|/|\band\b|\bplus\b", text.lower()):
        x = re.sub(r"^(?:the|a|an)\s+", "", x.strip(" .\"'"))
        if x and len(x.split()) <= 4 and x not in out and not x.startswith(("different", "other", "another")):
            out.append(x)
    return out[:8]


def _absent(run, things):
    """The things the reference really does not have: each one is checked once with a yes/no question to the
    vision model about the reference alone (much more reliable than the critique's list), and remembered."""
    checked = run.setdefault("absent_check", {})
    out, changed = [], False
    for th in things:
        if th not in checked:
            try:
                checked[th] = not vision.has(runs.path(run, "reference.png"), th)
            except Exception:
                continue
            changed = True
        if checked[th]:
            out.append(th)
    if changed:
        runs.save(run)
    return out


def _flagged(run, upto, after=0):
    """{thing: in how many renders} for attempts after `after` up to `upto`, only things the reference really
    lacks. Counts critique flags, and direct checks of renders (see _check_render), whichever is higher."""
    count = {}
    for a in runs.attempts(run):
        if after < a["n"] <= upto:
            for x in _not_in_reference(a.get("critique")):
                count[x] = count.get(x, 0) + 1
    keep = set(_absent(run, list(count)))
    out = {x: c for x, c in count.items() if x in keep}
    seen = {}
    for n, things in run.get("render_has", {}).items():
        if after < int(n) <= upto:
            for x in things:
                seen[x] = seen.get(x, 0) + 1
    for x, c in seen.items():
        out[x] = max(out.get(x, 0), c)
    # 'three figures' is absent when the reference has five: a count, not a thing to remove. ('dragon head' stays,
    # though the reference has a head.)
    for x in [x for x in out if x.split()[0] in NUMBER_WORDS and " " in x]:
        if not _absent(run, [x.split(maxsplit=1)[1]]):
            out.pop(x)
    # Something "absent" that nearly every render shows is most likely in the reference after all: ask again.
    checks = sum(1 for n in run.get("render_has", {}) if after < int(n) <= upto)
    for x in [x for x, c in out.items() if c >= 4 and c >= 0.7 * max(checks, c)]:
        if _recheck(run, x):
            out.pop(x)
    return out


def _recheck(run, thing):
    """True if a second, looser look finds `thing` in the reference after all (then it is no longer absent)."""
    done = run.setdefault("absent_recheck", {})
    if thing not in done:
        try:
            done[thing] = vision.has(runs.path(run, "reference.png"), thing, votes=5, loose=True)
        except Exception:
            return False
        if done[thing]:
            run.setdefault("absent_check", {})[thing] = False
        runs.save(run)
    return done[thing]


NUMBER_WORDS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "several", "many", "multiple",
                *map(str, range(2, 21))}


def _check_render(run, item):
    """Ask, for this render, about each thing the reference is known not to have ('Is there a hood?').
    The critique often misses these; a direct yes/no question does not. Remembered per attempt."""
    absent = [x for x, no in run.get("absent_check", {}).items() if no]
    has = run.setdefault("render_has", {})
    key = str(item["n"])
    if not absent or key in has:
        return has.get(key, [])
    found = []
    for th in absent[:6]:
        try:
            if vision.has(runs.path(run, item["image"]), th):
                found.append(th)
        except Exception:
            return []
    has[key] = found
    runs.save(run)
    return found


def _asked_for(run, prompt, things):
    """Which of `things` the prompt mentions at all, 'no hood' included. Matched on the last word ('black crow' ->
    'crow'), and only when that word alone is absent too ('simple staff' is absent, but the reference has a staff)."""
    low, out = prompt.lower(), []
    for th in things:
        head = th.split()[-1]
        stem = head[:-1] if head.endswith("s") and len(head) > 4 else head
        if len(stem) > 2 and head not in out and re.search(r"\b" + re.escape(stem), low):
            if head == th or _absent(run, [head]):
                out.append(head)
    return out


def _other_models(items):
    """Installed models not tried yet, when only one model has been tried so far (else [])."""
    tried = {a["model"] for a in items}
    if len(tried) != 1:
        return []
    out = []
    for m in config.models():
        if m in tried:
            continue
        try:
            if comfy.missing_files(m):
                continue
        except comfy.ComfyError:
            pass
        out.append(m)
    return out


MIRROR_GAIN = 3  # composition points a flipped render must gain before the agent is told it is mirrored


def _mirrored(item):
    """The composition gain if the render were flipped left to right, when it is big enough to matter."""
    g = (item or {}).get("scores", {}).get("details", {}).get("mirror_gain")
    return g if g is not None and g >= MIRROR_GAIN else None


def _medium_of(item):
    """The medium a render most reads as."""
    m = _media(item)[1]
    return m[0][0] if m else None


def _tip(run, prog):
    """When to use a batch tool. Left alone, the agent only changes words, one at a time, on one seed."""
    if prog["should_stop"]:
        return None
    items = runs.scored(run)
    b = runs.best(run)
    last = max((a["n"] for a in items if a.get("batch")), default=0)
    since = sum(1 for a in items if a["n"] > last)
    seeds_tried = any("Seed test" in a.get("reasoning", "") for a in items)
    parts = {k: b["scores"][k] for k in ("content", "style", "color", "composition")}
    if run.get("first_drafts") and not run.get("fresh_looks") and prog["rounds_done"] <= 3:
        tried = _drafts_tried(run, items)
        if not tried:
            return ("The vision model's first drafts have not been tried: call try_drafts(run_id, reasoning). It "
                    "renders them exactly as written. They read the image differently from your prompts; "
                    "whichever prompt scores best is the one to build on.")
        if len(tried) == len(items) and prog["rounds_done"] <= 2:
            return ("Those were the vision model's drafts. Now add 2 or 3 first drafts of your own: look at the "
                    "reference and describe it in your own words, with the look words you would use for this "
                    "medium (technique, texture, palette, light). Do not reuse the vision model's sentences. Call "
                    "try_variants(run_id, prompts, reasoning). The best prompt of both kinds then goes to the "
                    "other models.")
    if len(items) == 1 and not last:
        return ("Only one first draft so far, and the first idea decides the whole run: call try_variants(run_id, "
                "prompts, reasoning) with 3 different readings of the image before refining one.")
    others = _other_models(items)
    if others and len(items) >= 3:
        listing = "; ".join(f"{m} ({config.models()[m].get('best_for', '')})" for m in others)
        return (f"Only {items[0]['model']} has been tried, and each model wins on different looks. Call "
                f"try_variants(run_id, prompts=[the best prompt], reasoning, models=[2 or 3 of these that fit this "
                f"look]): {listing}. Adapt the prompt to each model's prompt_style if needed.")
    look = _look_tip(run, prog, b)
    if look:
        return look
    flagged = _flagged(run, items[-1]["n"]) if items else {}
    asked = _asked_for(run, b["settings"]["prompt"], flagged)
    if asked:
        return (f"The best prompt (#{b['n']}) mentions {', '.join(asked)}, which the reference does not have (checked). "
                "Delete every mention, 'no ...' included; nothing else will fix the content.")
    # Only what still comes back in the last 6 renders: an early hood must not hide every later tip.
    recent = _flagged(run, items[-1]["n"], after=items[-7]["n"]) if len(items) > 6 else flagged
    stubborn = [x for x, c in recent.items() if c >= 2]
    if stubborn:
        return (f"The image model keeps adding {', '.join(stubborn)} on its own (in {max(recent[x] for x in stubborn)} "
                "of the last renders), though the reference has none. Some word in the prompt brings it along (a character type "
                "like 'lich', 'wizard', 'monk' or a garment like 'cloak'): call try_variants with 3 prompts that "
                "replace those words with plain descriptions and state what is there instead, early.")
    if _mirrored(b) and since >= 1:
        return (f"The best attempt (#{b['n']}) is mirrored: left and right are swapped compared with the reference. "
                "Rewrite the positions as 'on the left of the picture' / 'on the right of the picture' (never "
                "'his left hand'), then call try_seeds or try_variants: the seed also flips layouts.")
    ref_m, _ = _media(b)
    found = any(_medium_of(a) == ref_m[0][0] for a in items) if ref_m else True
    if not found and (len(items) == 3 or since >= 3):
        return (f"No render so far reads as the reference's medium, {ref_m[0][0]}. Call try_variants(run_id, prompts, "
                f"reasoning) with 3 drafts that open with that medium in different words: '{ref_m[0][0]}' as is; "
                f"a blend with the second guess ({ref_m[1][0]}); and your own words for what you see. Keep the "
                f"subject and layout of the best prompt.")
    if (parts["composition"] < 60 and min(parts, key=parts.get) == "composition"
            and since >= 2 and (not seeds_tried or since >= 4)):
        return ("Composition is the weakest part, and the seed decides much of the layout: call "
                "try_seeds(run_id) to render the best prompt with 4 new seeds and keep the best one.")
    if prog["plateau"] and since >= 3:
        return ("The score is stuck. Call try_variants(run_id, prompts, reasoning) with 3 clearly different "
                "rewrites of the best prompt (for example: lead with the medium; lead with the layout and sizes; "
                "much shorter), instead of changing one word at a time.")
    return None


def _look_tip(run, prog, b):
    """The tip for a stuck run: new prompts from the vision model (see _fresh_look). None when no look is due."""
    given = run.get("fresh_looks", [])
    if given and given[-1]["round"] == prog["rounds_done"]:
        look = given[-1]  # made a moment ago for this round: the same answer is being read again
    elif prog.get("fresh_look_due"):
        look = _fresh_look(run, b, prog["rounds_done"])
    else:
        return None
    n, c = len(look["prompts"]), look["corrected"]
    if n < 2:
        return None
    kinds = []
    if c:
        kinds.append(f"{c} are the best prompt, corrected after comparing the best render with the reference")
    if n - c:
        kinds.append(f"{n - c} are written from scratch from the reference alone")
    return ("The score is stuck, so the vision model took a fresh look at the reference. fresh_look.prompts holds "
            f"{n} new prompts: {'; '.join(kinds)}. Call try_drafts(run_id, reasoning) now: it renders them exactly "
            "as written (the point is to test ideas that are not in your prompt). Then build on whichever prompt "
            "scores best.")


def _pending_look(run, prog):
    """The fresh look that came with the last answer, as long as no round has been played since."""
    look = (run.get("fresh_looks") or [None])[-1]
    return look if look and look["round"] == prog["rounds_done"] and len(look["prompts"]) >= 2 else None


def _fresh_look(run, b, rounds_done):
    """New prompts for a stuck run, written by the vision model, which sees the images. Left alone, the agent
    rewrites its own best prompt again and again and stays in the same rut. Two kinds: the best prompt corrected
    after comparing its render with the reference, and drafts written from the reference alone, as at the start.
    When the best attempt is still the one of the last look, all are written from scratch.
    What the tests on finished runs showed decides the mix. From a best of GOOD on, a prompt written from scratch
    never won and the smallest correction won most often: corrected prompts only. Below, a draft from scratch
    sometimes won by far (the run had locked onto a wrong description) and the smallest correction never won.
    Remembered in the run with the round it was given at (the stop rules count from there)."""
    ref = runs.path(run, "reference.png")
    given = run.setdefault("fresh_looks", [])
    media = [m for m, _ in (_media(b)[0] or scoring.medium_guess(ref))]
    good = b["scores"]["total"] >= runs.GOOD
    corrected, fresh = [], []
    if not (given and given[-1].get("attempt") == b["n"]):
        try:
            # The three redrafts: the single biggest fix; every fix; every fix, medium first.
            d = vision.redraft(ref, runs.path(run, b["image"]), b["settings"]["prompt"])
            corrected = d if good else (d[1:] or d)
        except Exception:
            pass
    try:
        if not good:
            fresh = _first_drafts(ref, media) if not corrected else vision.drafts(ref, media, temperature=0.9)[:2]
    except Exception:
        pass
    old = {a["settings"]["prompt"] for a in runs.attempts(run)}
    prompts = [p for p in dict.fromkeys(corrected + fresh) if p not in old][:4]
    look = {"round": rounds_done, "attempt": b["n"], "prompts": prompts,
            "corrected": sum(1 for p in prompts if p in corrected)}
    given.append(look)
    runs.save(run)
    return look


def status(run_id=None):
    """Where a run stands: rounds, best score, stop rules, and the best attempt's settings."""
    run = runs.load(run_id)
    b = runs.best(run)
    out = {"run_id": run["id"], "status": run["status"], "progress": runs.progress(run)}
    if b:
        out["best"] = {"attempt": b["n"], "model": b["model"], "score": b["scores"]["total"],
                       "prompt": b["settings"]["prompt"], "image": str(runs.path(run, b["image"]))}
    look = _pending_look(run, out["progress"])
    if look and run["status"] == "running":
        out["fresh_look"] = {"prompts": look["prompts"],
                             "note": "Not tried yet: call try_drafts(run_id, reasoning)."}
    return out


def history(run_id=None):
    """Every attempt in one short table: score, model, the change made and why."""
    run = runs.load(run_id)
    rows = []
    for a in runs.attempts(run):
        s = a.get("scores") or {}
        rows.append({"n": a["n"], "state": a.get("state"), "model": a["model"], "total": s.get("total"),
                     "parts": {k: s.get(k) for k in ("content", "style", "color", "composition")} if s else None,
                     "seed": a["settings"].get("seed"), "cfg": a["settings"].get("cfg"),
                     "steps": a["settings"].get("steps"), "loras": a.get("loras") or None,
                     "reasoning": a.get("reasoning", "")[:300], "prompt": a["settings"]["prompt"]})
    return {"run_id": run["id"], "attempts": rows, "progress": runs.progress(run)}


def finish(run_id, summary):
    """End the run: write the recipe for the best attempt, with a ComfyUI workflow."""
    run = runs.load(run_id)
    b = runs.best(run)
    if not b:
        raise runs.RunError("No scored attempt yet: nothing to export.")
    prog = runs.progress(run)
    if prog["rounds_done"] < prog["min_rounds"] and not prog["should_stop"]:
        raise runs.RunError(f"Only {prog['rounds_done']} round(s) done. Make at least {prog['min_rounds']} attempts "
                            "before finishing: keep improving the weakest score part.")
    lim = run["limits"]
    # From 80 on the agent may stop after plateau_rounds rounds without a gain. Below 80 it may not give up before
    # the automatic stall rule, which first lets the fresh looks have their rounds.
    if prog["best_score"] >= runs.GOOD:
        wait = max(0, lim["plateau_rounds"] - prog["rounds_since_best"])
    else:
        wait = prog["stall_in"] or 0
    if not prog["should_stop"] and prog["best_score"] < lim["target_score"] and not wait and _pending_look(run, prog):
        raise runs.RunError("Not yet: the last answer brought a fresh look, new prompts from the vision model that have "
                            "not been tried. Call try_drafts(run_id, reasoning) first. If that round brings no gain, "
                            "you may finish.")
    if not prog["should_stop"] and prog["best_score"] < lim["target_score"] and wait:
        raise runs.RunError(f"Not yet: the best is {prog['best_score']} (target {lim['target_score']}) and the last new best "
                            f"came {prog['rounds_since_best']} round(s) ago. Keep going: the run may end after {wait} more "
                            "round(s) without a gain. Follow the tip if the last answer had one; otherwise try a bigger "
                            "change: try_variants with clearly different rewrites, other models, or try_seeds.")
    shutil.copyfile(runs.path(run, b["image"]), runs.path(run, "best.png"))
    runs.path(run, "best_workflow_api.json").write_text(json.dumps(b["graph"], indent=2), encoding="utf-8")
    recipe = {"model": b["model"], "label": config.models()[b["model"]]["label"], "score": b["scores"]["total"],
              "attempt": b["n"], "settings": b["settings"], "loras": b.get("loras") or [],
              "files": comfy.load_template(b["model"])["files"], "summary": summary}
    runs.path(run, "recipe.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    run["status"] = "done"
    run["stop_reason"] = prog["should_stop"] or (f"the agent stopped: no gain in the last {prog['rounds_since_best']} rounds"
                                                 if prog["rounds_since_best"] else "the agent stopped")
    run["summary"] = summary
    run["finished"] = time.time()
    runs.save(run)
    return {"run_id": run["id"], "best_attempt": b["n"], "score": b["scores"]["total"],
            "report": report.build(run["id"]),
            "recipe": str(runs.path(run, "recipe.json")), "workflow": str(runs.path(run, "best_workflow_api.json")),
            "best_image": str(runs.path(run, "best.png"))}


def build_report(run_id=None):
    """Write (or rewrite) the run's HTML report. Returns its path."""
    return {"report": report.build(runs.load(run_id)["id"])}


def stop_vision():
    return {"vision": vision.stop()}
