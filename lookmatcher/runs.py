"""One run = one reference image and every attempt to match it, in runs/<date>_<name>/."""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import config

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


class RunError(RuntimeError):
    pass


def render_size(width, height, megapixels=1.0, multiple=64):
    """Render size with the reference's aspect ratio, about 1 megapixel."""
    scale = (megapixels * 1024 * 1024 / (width * height)) ** 0.5
    return (max(multiple, round(width * scale / multiple) * multiple),
            max(multiple, round(height * scale / multiple) * multiple))


def run_dir(run_id):
    runs = config.runs_dir()
    if run_id in (None, "", "latest"):
        found = sorted((d for d in runs.iterdir() if (d / "run.json").exists()), key=lambda d: d.name)
        if not found:
            raise RunError("No run yet. Start one with an image.")
        return found[-1]
    d = runs / run_id
    if not (d / "run.json").exists():
        matches = [x for x in runs.iterdir() if (x / "run.json").exists() and run_id.lower() in x.name.lower()]
        if len(matches) != 1:
            raise RunError(f"No single run matches '{run_id}'.")
        d = matches[0]
    return d


def load(run_id):
    d = run_dir(run_id)
    return json.loads((d / "run.json").read_text(encoding="utf-8"))


def save(run):
    d = config.runs_dir() / run["id"]
    tmp = d / "run.json.tmp"
    tmp.write_text(json.dumps(run, indent=2), encoding="utf-8")
    tmp.replace(d / "run.json")


def touch(run):
    run["last_activity"] = time.time()
    save(run)


def create(image, note=None):
    src = Path(image)
    if not src.is_file() or src.suffix.lower() not in IMAGE_EXTS:
        raise RunError(f"Not an image file: {image}")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", src.stem)[:40].strip("_") or "image"
    run_id = f"{datetime.now():%Y%m%d-%H%M%S}_{name}"
    d = config.runs_dir() / run_id
    (d / "renders").mkdir(parents=True)
    img = Image.open(src)
    img = img.convert("RGB")
    img.save(d / "reference.png")
    w, h = render_size(*img.size)
    m = config.load()["match"]
    run = {
        "id": run_id, "source": str(src), "note": note or "", "created": time.time(), "last_activity": time.time(),
        "reference": "reference.png", "reference_size": list(img.size), "render_size": [w, h],
        "seed": 42, "status": "running",
        "limits": {"min_rounds": m.get("min_rounds", 1), "max_rounds": m["max_rounds"], "target_score": m["target_score"], "minutes": m["minutes"],
                   "plateau_rounds": m["plateau_rounds"],
                   "stall_rounds": m.get("stall_rounds", 0), "fresh_looks": m.get("fresh_looks", 0)},
    }
    save(run)
    return run


def path(run, *parts):
    return config.runs_dir() / run["id"] / Path(*parts)


def attempts(run):
    f = path(run, "attempts.jsonl")
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_attempts(run, items):
    f = path(run, "attempts.jsonl")
    tmp = f.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(a) + "\n" for a in items), encoding="utf-8")
    tmp.replace(f)


def add_attempt(run, item):
    items = attempts(run)
    item["n"] = len(items) + 1
    items.append(item)
    write_attempts(run, items)
    return item


def update_attempt(run, item):
    items = attempts(run)
    items[item["n"] - 1] = item
    write_attempts(run, items)


def scored(run):
    return [a for a in attempts(run) if a.get("scores")]


def best(run):
    done = scored(run)
    return max(done, key=lambda a: a["scores"]["total"]) if done else None


LUCK = 2  # points one render can owe to its seed: two seeds of one prompt differ by about 2 at the median


def lead(run):
    """The model and prompt that score best on average over their seeds: which model to keep working on.
    The best single render stays the run's result, but it is a poor guide: in the benchmark, the two runs that moved
    to another model because of one high render (its other seed scored 6 to 8 points lower) ended 7 and 9 points
    below the same image's other run. A prompt rendered once counts LUCK points lower."""
    groups = {}
    for a in scored(run):
        groups.setdefault((a["model"], a["settings"]["prompt"]), []).append(a["scores"]["total"])
    if not groups:
        return None
    (model, prompt), v = max(groups.items(), key=lambda g: sum(g[1]) / len(g[1]) - (LUCK if len(g[1]) == 1 else 0))
    return {"model": model, "prompt": prompt, "average": round(sum(v) / len(v), 1), "renders": len(v)}


def round_totals(run):
    """The best total of each round. A batch (several seeds or prompts tried in one call) is one round."""
    out, where = [], {}
    for a in scored(run):
        g, t = a.get("batch"), a["scores"]["total"]
        if g is None:
            out.append(t)
        elif g in where:
            out[where[g]] = max(out[where[g]], t)
        else:
            where[g] = len(out)
            out.append(t)
    return out


LOOK_ROUNDS = 3  # rounds a fresh look gets (its own batch and two more) before another look or the stall stop
GOOD = 80  # from this best score on, the run is on the right track: one look per new best, and the agent may stop early


def _stalled(totals, lim):
    k = lim.get("stall_rounds")
    return bool(k) and len(totals) > k and max(totals[-k:]) <= max(totals[:-k])


def _plateau(totals, lim):
    """The best score has not risen by at least 1 point in the last plateau_rounds rounds."""
    n = lim["plateau_rounds"]
    return len(totals) > n and max(totals[-n:]) < max(totals[:-n]) + 1.0


def _look_running(totals, looks):
    return bool(looks) and len(totals) - looks[-1] < LOOK_ROUNDS


def _look_due(totals, looks, lim):
    """A stuck run gets a fresh look from the vision model (see tools._fresh_look): when the score is on a plateau,
    the last look has had its rounds, and fewer than fresh_looks looks were given since the last new best (one, from
    a best of GOOD on). At most twice fresh_looks in a run. `looks`: the round counts at which looks were given."""
    if not totals or _look_running(totals, looks) or not _plateau(totals, lim):
        return False
    n = lim.get("fresh_looks", 0)
    best_round = totals.index(max(totals)) + 1
    since = sum(1 for r in looks if r >= best_round)
    return len(looks) < 2 * n and since < (min(n, 1) if max(totals) >= GOOD else n)


def _stall_stop(totals, looks, lim):
    """No new best in stall_rounds rounds, and no fresh look due or still running."""
    return _stalled(totals, lim) and not _look_due(totals, looks, lim) and not _look_running(totals, looks)


def _stall_in(totals, looks, lim):
    """How many more rounds without a gain until the stall rule stops the run (None: it never will)."""
    if not lim.get("stall_rounds") or not totals:
        return None
    t, l = list(totals), list(looks)
    for i in range(100):
        if _stall_stop(t, l, lim):
            return i
        if _look_due(t, l, lim):
            l.append(len(t))
        t.append(0)
    return None


def looks(run):
    """The round counts at which this run was given a fresh look."""
    return [x["round"] for x in run.get("fresh_looks", [])]


def progress(run):
    """Where the run stands against its stop rules. A batch counts as one round."""
    lim = run["limits"]
    totals = round_totals(run)
    done = totals
    top = max(totals) if totals else None
    minutes = (time.time() - run["created"]) / 60
    given = looks(run)
    stop = None
    if len(done) < lim.get("min_rounds", 1) and minutes < lim["minutes"]:
        stop = None
    elif top is not None and top >= lim["target_score"]:
        stop = f"target score {lim['target_score']} reached"
    elif _stall_stop(totals, given, lim):
        stop = f"no new best score in {lim['stall_rounds']} rounds"
    elif len(done) >= lim["max_rounds"]:
        stop = f"round limit {lim['max_rounds']} reached"
    elif minutes >= lim["minutes"]:
        stop = f"time budget {lim['minutes']} min used"
    return {
        "rounds_done": len(done), "min_rounds": lim.get("min_rounds", 1), "rounds_left": max(0, lim["max_rounds"] - len(done)),
        "attempts_done": len(scored(run)), "best_score": top, "best_attempt": best(run)["n"] if done else None,
        "minutes_used": round(minutes, 1), "plateau": _plateau(totals, lim), "should_stop": stop,
        "rounds_since_best": (len(totals) - 1 - totals.index(top)) if totals else 0,
        "fresh_look_due": not stop and _look_due(totals, given, lim),
        "stall_in": _stall_in(totals, given, lim),
    }
