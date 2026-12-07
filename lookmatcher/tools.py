"""The operations behind the MCP tools and the command line. Each one returns a plain dict."""
import json
import shutil
import time

from . import comfy, config, report, runs, scoring, vision


def _wait():
    return config.load()["comfyui"]["wait_seconds"]


def list_models():
    """The image models the agent may use, their prompt style, defaults and LoRAs."""
    out = []
    for m in config.models().values():
        tpl = comfy.load_template(m["name"])
        try:
            loras = comfy.loras(m["lora_folder"]) if m.get("lora_folder") else []
        except comfy.ComfyError:
            loras = []
        out.append({"model": m["name"], "label": m["label"], "prompt_style": m.get("prompt_style", ""),
                    "defaults": tpl["defaults"], "loras": loras})
    return {"models": out, "comfyui_running": comfy.running()}


def start_match(image, note=None):
    """Start a run for one reference image. Reads its size and colors; describes it if the vision model is up."""
    run = runs.create(image, note)
    ref = runs.path(run, "reference.png")
    pal, _, _ = scoring.palette(ref)
    run["palette"] = pal
    runs.save(run)
    out = {"run_id": run["id"], "reference": str(ref), "render_size": run["render_size"], "palette": pal,
           "limits": run["limits"], "models": [m["name"] for m in config.models().values()]}
    out.update(analyze_reference(run["id"]))
    out["report"] = _report(run)
    return out


def analyze_reference(run_id):
    """The vision model's description of the reference's look (saved in the run)."""
    run = runs.load(run_id)
    f = runs.path(run, "analysis.json")
    if f.exists():
        return {"analysis": json.loads(f.read_text(encoding="utf-8"))}
    state = vision.start(wait_seconds=45)
    if state != "ready":
        return {"analysis": None, "note": "The vision model is loading. Call analyze_reference again in a minute."}
    a = vision.describe(runs.path(run, "reference.png"))
    f.write_text(json.dumps(a, indent=2), encoding="utf-8")
    runs.touch(run)
    return {"analysis": a}


def _settings(run, model, prompt, seed, width, height, steps, cfg, sampler, scheduler):
    if model not in config.models():
        raise runs.RunError(f"Unknown model '{model}'. Use one of: {', '.join(config.models())}.")
    if not prompt or not prompt.strip():
        raise runs.RunError("The prompt is empty.")
    w, h = run["render_size"]
    return {"prompt": prompt.strip(), "seed": run["seed"] if seed is None else int(seed),
            "width": int(width or w), "height": int(height or h),
            "steps": steps, "cfg": cfg, "sampler": sampler, "scheduler": scheduler}


def attempt(run_id, model, prompt, reasoning, seed=None, width=None, height=None, steps=None, cfg=None,
            sampler=None, scheduler=None, loras=None):
    """Render one attempt, score it against the reference, get the critique, log it with the reasoning."""
    run = runs.load(run_id)
    if run["status"] == "done":
        raise runs.RunError("This run is finished. Start a new one.")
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
    out = runs.path(run, "renders", f"{item['n']:02d}_{item['model']}.png")
    out.write_bytes(comfy.fetch(st["image"]))
    item["image"] = f"renders/{out.name}"
    ref = runs.path(run, "reference.png")
    item["scores"] = scoring.compare(ref, out)
    try:
        if vision.start(wait_seconds=30) == "ready":
            item["critique"] = vision.critique(ref, out)
        else:
            item["critique"] = None
    except vision.VisionError as e:
        item["critique"] = {"text": f"(no critique: {e})"}
    item["state"] = "done"
    runs.update_attempt(run, item)
    runs.touch(run)
    _report(run)
    return _summary(run, item)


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
    keys = ("matches", "biggest gap", "changes", "subject", "medium", "lighting", "color", "camera", "texture")
    return {
        "attempt": item["n"], "state": item["state"], "model": item["model"],
        "image": str(runs.path(run, item["image"])), "reference": str(runs.path(run, "reference.png")),
        "scores": item["scores"],
        "vs_best_before": None if best_before is None else round(item["scores"]["total"] - best_before, 1),
        "critique": {k: c[k] for k in keys if c.get(k)} or c.get("text"),
        "progress": runs.progress(run),
    }


def status(run_id=None):
    """Where a run stands: rounds, best score, stop rules, and the best attempt's settings."""
    run = runs.load(run_id)
    b = runs.best(run)
    out = {"run_id": run["id"], "status": run["status"], "progress": runs.progress(run)}
    if b:
        out["best"] = {"attempt": b["n"], "model": b["model"], "score": b["scores"]["total"],
                       "prompt": b["settings"]["prompt"], "image": str(runs.path(run, b["image"]))}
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
    shutil.copyfile(runs.path(run, b["image"]), runs.path(run, "best.png"))
    runs.path(run, "best_workflow_api.json").write_text(json.dumps(b["graph"], indent=2), encoding="utf-8")
    recipe = {"model": b["model"], "label": config.models()[b["model"]]["label"], "score": b["scores"]["total"],
              "attempt": b["n"], "settings": b["settings"], "loras": b.get("loras") or [],
              "files": comfy.load_template(b["model"])["files"], "summary": summary}
    runs.path(run, "recipe.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    run["status"] = "done"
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
