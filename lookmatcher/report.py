"""One HTML page per run: reference vs best, the convergence chart, every attempt, the recipe.

Written into the run folder after every attempt, so it is live while the run goes
(it reloads itself every 15 seconds until the run is done). Works offline.
"""
import html
import json
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config, runs, scoring, theme

THUMB = 320


def _thumb(run, rel):
    """A small WebP copy for the page (the full PNG stays next to it)."""
    src = runs.path(run, rel)
    out = runs.path(run, "thumbs", src.stem + ".webp")
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        out.parent.mkdir(exist_ok=True)
        img = Image.open(src).convert("RGB")
        img.thumbnail((THUMB * 2, THUMB * 2), Image.LANCZOS)
        img.save(out, "WEBP", quality=88)
    return f"thumbs/{out.name}"


def _e(text):
    return html.escape(str(text or ""))


def _chart(items, target):
    """Convergence chart as inline SVG: one dot per attempt, the best-so-far line, the target."""
    w, h, left, right, top, bottom = 760, 300, 44, 80, 16, 44
    pw, ph = w - left - right, h - top - bottom
    n = max(len(items), 2)
    x = lambda i: left + (i - 1) * pw / (n - 1)
    y = lambda v: top + ph * (1 - v / 100)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="chart-title" class="chart">']
    for v in (0, 25, 50, 75, 100):
        parts.append(f'<line x1="{left}" x2="{left + pw}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                     f'<text x="{left - 8}" y="{y(v) + 4:.1f}" class="tick" text-anchor="end">{v}</text>')
    step = max(1, len(items) // 12)
    for a in items[::step]:
        parts.append(f'<text x="{x(a["n"]):.1f}" y="{top + ph + 18}" class="tick" text-anchor="middle">{a["n"]}</text>')
    parts.append(f'<text x="{left + pw / 2}" y="{h - 6}" class="axis" text-anchor="middle">attempt</text>')
    parts.append(f'<line x1="{left}" x2="{left + pw}" y1="{y(target):.1f}" y2="{y(target):.1f}" class="target"/>'
                 f'<text x="{left + 6}" y="{y(target) - 6:.1f}" class="tick">target {target:g}</text>')
    best, pts = 0, []
    for a in items:
        best = max(best, a["scores"]["total"])
        pts.append((x(a["n"]), y(best)))
    if pts:
        path = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}" + "".join(
            f"H{px:.1f}V{py:.1f}" for px, py in pts[1:])
        parts.append(f'<path d="{path}" class="best-line"/>')
        parts.append(f'<text x="{pts[-1][0] + 8:.1f}" y="{pts[-1][1] + 4:.1f}" class="label">best {best:.1f}</text>')
    for a in items:
        s = a["scores"]["total"]
        parts.append(f'<circle cx="{x(a["n"]):.1f}" cy="{y(s):.1f}" r="5" class="dot" data-n="{a["n"]}"/>')
    # Hit targets wider than the marks, one per attempt.
    for a in items:
        parts.append(f'<rect x="{x(a["n"]) - pw / (2 * (n - 1)):.1f}" y="{top}" width="{pw / (n - 1):.1f}" '
                     f'height="{ph}" class="hit" data-n="{a["n"]}"/>')
    parts.append("</svg>")
    return "".join(parts)


def _reads(s):
    """'reads as: digital painting', marked when it is not the reference's medium."""
    d = s.get("details", {})
    ren, ref = d.get("medium_render"), d.get("medium_reference")
    if not ren or not ref:
        return ""
    off = ren[0][0] != ref[0][0]
    return (f'<div class="reads{" off" if off else ""}">reads as: {_e(ren[0][0])}'
            + (f' · reference: {_e(ref[0][0])}' if off else "") + "</div>")


def _now_panel(run, prog, best, done):
    """Where the run stands, in plain words: round, best so far, what the agent is trying, when it stops."""
    lim = run["limits"]
    minutes = ((run.get("finished") or time.time()) - run["created"]) / 60
    rows = [("round", f'{prog["rounds_done"]} of at most {lim["max_rounds"]} · {prog["attempts_done"]} renders · '
                      f'{minutes:.0f} min')]
    if best:
        rows.append(("best so far", f'{best["scores"]["total"]:.1f} · attempt {best["n"]} · {_label(best["model"])}'))
    if done:
        why = run.get("stop_reason") or prog.get("should_stop") or "the agent judged it as close as it can get"
        rows.append(("finished", why))
    else:
        last = runs.attempts(run)[-1] if runs.attempts(run) else None
        if last:
            doing = (last.get("reasoning") or "").split(". ", 1)
            doing = doing[1] if doing[0].startswith(("Variant", "Seed test")) and len(doing) > 1 else last.get("reasoning", "")
            rows.append(("trying now", f'{_label(last["model"])}: {doing[:260]}'))
        left = []
        if prog["rounds_done"] < lim["min_rounds"]:
            left.append(f'at least {lim["min_rounds"] - prog["rounds_done"]} more rounds first')
        left.append(f'score {lim["target_score"]} reached')
        stall = lim.get("stall_rounds")
        if stall:
            left.append(f'{max(0, stall - prog["rounds_since_best"])} more rounds without a new best')
        left.append(f'round {lim["max_rounds"]}')
        left.append(f'{max(0, lim["minutes"] - prog["minutes_used"]):.0f} more minutes')
        rows.append(("stops at", left[0] + ", then at the first of: " + ", ".join(left[1:])
                     if left[0].startswith("at least") else "the first of: " + ", ".join(left)))
    body = "".join(f"<div><span>{k}</span><b>{_e(v)}</b></div>" for k, v in rows)
    return f'<div class="card-box now"><div class="now-title">{"Finished" if done else "Now"}</div>{body}</div>'


def _groups(run):
    """The attempts grouped by round: a batch (several renders at once) is one round."""
    groups, where = [], {}
    for a in runs.attempts(run):
        g = a.get("batch")
        if g and g in where:
            groups[where[g]].append(a)
            continue
        if g:
            where[g] = len(groups)
        groups.append([a])
    return groups


def _kind(group, i):
    models = {a["model"] for a in group}
    if any(a.get("reasoning", "").startswith("Seed test") for a in group):
        return f"The best prompt again, with {len(group)} new seeds"
    if len(models) > 1:
        return f"The same prompt on {len(models)} models"
    if len(group) > 1:
        return f"{len(group)} first drafts in different styles" if i == 1 else f"{len(group)} different rewrites"
    return "First draft" if i == 1 else "One change"


def _why(a):
    text = a.get("reasoning", "")
    if text.startswith("Seed test"):
        return "Same prompt and settings, new seeds: the seed decides much of the layout."
    if text.startswith("Variant") and ". " in text:
        text = text.split(". ", 1)[1]
    return text


def _plan(run, done):
    """The five stages every run goes through, with the ones done ticked and the current one marked."""
    groups = _groups(run)
    multi = any(len({a["model"] for a in g}) > 1 for g in groups)
    states = [
        runs.path(run, "analysis.json").exists(),
        len(groups) >= 1,
        multi or (len(groups) > 2 and "skipped"),
        done,
        done,
    ]
    names = ["Read the image", "Try 3 styles", "Try other models", "Small fixes, round by round", "Finish"]
    cur = next((k for k, st in enumerate(states) if not st), None)
    steps = []
    for k, (name, st) in enumerate(zip(names, states)):
        cls = "done" if st is True else ("skip" if st == "skipped" else ("now" if k == cur else "later"))
        mark = {"done": "✓", "skip": "–", "now": "●", "later": ""}[cls]
        steps.append(f'<li class="{cls}"><i>{mark}</i>{k + 1}. {name}' + (" (one model only)" if cls == "skip" else "") + "</li>")
    return f'<h2>The plan</h2><ol class="plan">{"".join(steps)}</ol>'


def _rounds(run, best):
    out = ['<h2>Round by round</h2><p class="sub">What the agent tried each round, why, and what came of it. '
           'Click a picture to open it full size.</p>']
    best_before = None
    for i, g in enumerate(_groups(run), 1):
        scored = [a for a in g if a.get("scores")]
        top = max((a["scores"]["total"] for a in scored), default=None)
        if top is None:
            waiting = any(a.get("state") in ("rendering", "queued") for a in g)
            result, rcls = ("Rendering…" if waiting else "Failed: " + (g[0].get("error") or "")[:160]), "mid"
        elif best_before is None:
            result, rcls = f"First best: {top:.1f}", "up"
        elif top > best_before:
            result, rcls = f"New best: {top:.1f} (+{top - best_before:.1f})", "up"
        else:
            result, rcls = f"No gain: the best stays {best_before:.1f}", "mid"
        cells = []
        for a in g:
            label = f'#{a["n"]} · {_label(a["model"])}'
            if a.get("scores"):
                st = a["settings"]
                is_best = best and a["n"] == best["n"]
                cells.append(
                    f'<figure class="rc{" best" if is_best else ""}" id="a{a["n"]}"><a href="{_e(a["image"])}">'
                    f'<img loading="lazy" src="{_thumb(run, a["image"])}" alt="attempt {a["n"]}"></a>'
                    f'<figcaption><b>{a["scores"]["total"]:.1f}</b>{" · best" if is_best else ""}<br>{_e(label)}'
                    f'<details><summary>prompt</summary>{_e(st["prompt"])}'
                    f'<br><br>seed {st.get("seed")} · {st.get("steps")} steps · CFG {st.get("cfg")} · '
                    f'{st.get("width")}×{st.get("height")}</details></figcaption></figure>')
            else:
                cells.append(f'<figure class="rc" id="a{a["n"]}"><div class="ph">{_e(a.get("state", ""))}</div>'
                             f'<figcaption>{_e(label)}</figcaption></figure>')
        out.append(f'<div class="round"><div class="rh"><span>Round {i}</span>{_e(_kind(g, i))}</div>'
                   f'<p class="rwhy">{_e(_why(g[0])[:500])}</p><div class="rcells">{"".join(cells)}</div>'
                   f'<div class="rres {rcls}">{_e(result)}</div></div>')
        if top is not None:
            best_before = top if best_before is None else max(best_before, top)
    return "".join(out)


def _label(model):
    return config.models().get(model, {}).get("label", model)


def _models_section(items, best):
    """One card per model tried: best score, renders, the winner marked; installed models not tried listed."""
    by = {}
    for a in items:
        by.setdefault(a["model"], []).append(a["scores"]["total"])
    cards = []
    for m, scores in sorted(by.items(), key=lambda kv: -max(kv[1])):
        win = best and m == best["model"]
        cards.append(f'<div class="tile{" key" if win else ""}"><b>{max(scores):.1f}</b>'
                     f'<span>{_e(_label(m))} · {len(scores)} render{"s" if len(scores) > 1 else ""}'
                     f'{" · best" if win else ""}</span></div>')
    untried = []
    try:
        from . import comfy
        untried = [m for m in config.models() if m not in by and not comfy.missing_files(m)]
    except Exception:
        pass
    note = (f'<p class="sub">Installed but not tried: {_e(", ".join(_label(m) for m in untried))}.</p>'
            if untried else "")
    return ('<h2>Models</h2><p class="sub">Best score of each image model the agent tried.</p>'
            f'<div class="tiles">{"".join(cards)}</div>{note}')


def _gif(run, items, ref):
    """progression.gif: the reference next to each attempt that beat the best so far."""
    side = 384
    font = ImageFont.load_default(size=22)
    frames, best = [], -1
    ref_img = Image.open(ref).convert("RGB")
    ref_img.thumbnail((side, side))
    for a in items:
        s = a["scores"]["total"]
        if s <= best:
            continue
        best = s
        im = Image.open(runs.path(run, a["image"])).convert("RGB")
        im.thumbnail((side, side))
        canvas = Image.new("RGB", (side * 2 + 12, side + 44), (5, 3, 5))
        canvas.paste(ref_img, (0, 44))
        canvas.paste(im, (side + 12, 44))
        d = ImageDraw.Draw(canvas)
        d.text((8, 10), "reference", fill=(200, 200, 200), font=font)
        d.text((side + 20, 10), f"attempt {a['n']}   score {s:.1f}", fill=(245, 38, 201), font=font)
        frames.append(canvas)
    if frames:
        durations = [900] * (len(frames) - 1) + [2500]
        frames[0].save(runs.path(run, "progression.gif"), save_all=True, append_images=frames[1:],
                       duration=durations, loop=0, optimize=True)


CSS = theme.CSS  # the index page reuses it

JS = """
const tip=document.getElementById('tip');const data=JSON.parse(document.getElementById('att-data').textContent);
document.querySelectorAll('.chart .hit').forEach(r=>{
 const n=+r.dataset.n,a=data[n],dot=document.querySelector('.chart .dot[data-n="'+n+'"]');
 r.addEventListener('mousemove',e=>{tip.style.display='block';tip.style.left=Math.min(e.clientX+14,innerWidth-260)+'px';
  tip.style.top=(e.clientY+14)+'px';tip.innerHTML='<img src="'+a.thumb+'"><b>#'+n+' · '+a.total.toFixed(1)+'</b> '+
  a.model+'<br>'+a.why;dot&&dot.classList.add('on')});
 r.addEventListener('mouseleave',()=>{tip.style.display='none';dot&&dot.classList.remove('on')});
 r.addEventListener('click',()=>document.getElementById('a'+n).scrollIntoView({behavior:'smooth',block:'center'}));
});
document.querySelectorAll('.wipe').forEach(w=>{const t=w.querySelector('.top'),b=w.querySelector('.bar');
 const set=x=>{const r=w.getBoundingClientRect(),p=Math.max(0,Math.min(100,(x-r.left)/r.width*100));
  t.style.clipPath='inset(0 '+(100-p)+'% 0 0)';b.style.left=p+'%'};
 w.addEventListener('mousemove',e=>set(e.clientX));w.addEventListener('touchmove',e=>set(e.touches[0].clientX))});
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',()=>{
 navigator.clipboard.writeText(document.getElementById(b.dataset.copy).textContent);b.textContent='Copied'}));
"""


def build(run_id):
    run = runs.load(run_id)
    items = runs.scored(run)
    ref = runs.path(run, "reference.png")
    ref_thumb = _thumb(run, "reference.png")
    best = runs.best(run)
    prog = runs.progress(run)
    done = run["status"] == "done"
    target = run["limits"]["target_score"]
    thumbs = {a["n"]: _thumb(run, a["image"]) for a in items}
    _gif(run, items, ref)

    log = runs.path(run, "attempts.jsonl")
    last = max(run["created"], log.stat().st_mtime if log.exists() else 0)
    live = not done and theme.is_live(last)
    head = (theme.head(("LIVE · " if live else "") + f'{run["id"]} · Look Matcher', 15 if live else None, last)
            + "</head><body>" + theme.header(live=live) + "<main>")
    state = "finished" if done else ("running" if live else "stopped without finishing")
    out = [head, f'<h1>{_e(Path(run["source"]).name)}</h1><p class="sub">run {_e(run["id"])} · {state}</p>']

    minutes = ((run.get("finished") or time.time()) - run["created"]) / 60
    tiles = [("best score", f'{best["scores"]["total"]:.1f}' if best else "–"),
             ("attempts", str(len(items))), ("minutes", f"{minutes:.0f}"),
             ("best model", config.models().get(best["model"], {}).get("label", best["model"]) if best else "–")]
    out.append('<div class="tiles">' + "".join(f'<div class="tile{" key" if i == 0 else ""}"><b>{_e(v)}</b><span>{k}</span></div>'
                                                for i, (k, v) in enumerate(tiles)) + "</div>")
    out.append(_plan(run, done))
    out.append(_now_panel(run, prog, best, done))

    # Recipe.
    if best:
        st = best["settings"]
        loras = best.get("loras") or []
        rows = [("model", config.models().get(best["model"], {}).get("label", best["model"])),
                ("seed", st.get("seed")), ("steps", st.get("steps")), ("CFG", st.get("cfg")),
                ("sampler", " / ".join(str(x) for x in (st.get("sampler"), st.get("scheduler")) if x)), ("size", f'{st.get("width")} × {st.get("height")}'),
                ("LoRAs", ", ".join(f'{l["name"]} at {l.get("strength", 1)}' for l in loras) or "none")]
        files = ("Files in this folder: <code>recipe.json</code>, <code>best.png</code>, "
                 "<code>best_workflow_api.json</code> (load it in ComfyUI: Workflow → Open)." if done else
                 "The recipe files are written when the run finishes.")
        out.append(f'<h2>{"The recipe" if done else "Best recipe so far"}</h2><div class="card-box recipe">'
                   '<div class="label-row">Prompt <button data-copy="prompt">Copy</button></div>'
                   f'<pre id="prompt">{_e(st["prompt"])}</pre><div class="kv">'
                   + "".join(f"<div><span>{k}</span><b>{_e(v)}</b></div>" for k, v in rows)
                   + f'</div><p class="sub" style="margin:12px 0 0">{files}</p></div>')

    if run.get("summary"):
        out.append(f'<div class="card-box lead"><b>What made the difference</b> {_e(run["summary"])}</div>')

    # Reference vs best, side by side and as a wipe.
    if best:
        b_img = best["image"]
        out.append('<h2>Reference and best match</h2><div class="pair">'
                   f'<figure><img src="reference.png" alt="reference"><figcaption>Reference (the only input)</figcaption></figure>'
                   f'<figure class="best"><img src="{_e(b_img)}" alt="best attempt"><figcaption><b>Best: attempt {best["n"]} · {_e(_label(best["model"]))} · '
                   f'score {best["scores"]["total"]:.1f}</b> · {_e(scoring.verdict(best["scores"]["total"]))}</figcaption></figure></div>'
                   '<h2>Wipe</h2><p class="sub">Move the mouse over the image: reference on the left, best match on the right.</p>'
                   f'<div class="card-box" style="max-width:720px"><div class="wipe"><img src="{_e(b_img)}" alt="">'
                   f'<img class="top" src="reference.png" alt=""><div class="bar"></div>'
                   '<span class="lbl l">reference</span><span class="lbl r">best match</span></div></div>')
    else:
        out.append(f'<h2>Reference</h2><figure style="max-width:480px"><img src="reference.png" alt="reference"></figure>')

    # Round by round: what was tried, why, and what came of it.
    out.append(_rounds(run, best))

    # Which models were tried, and how each did.
    if items:
        out.append(_models_section(items, best))

    # Convergence chart.
    if items:
        out.append('<h2 id="chart-title">Convergence</h2>'
                   '<p class="sub">Score of every attempt against the reference (0–100). Hover a dot to see the image and the reason; click to jump to it.</p>'
                   '<div class="card-box"><div class="legend"><span><i style="background:var(--series-1)"></i>each attempt</span>'
                   '<span><i class="l" style="background:var(--series-2)"></i>best so far</span></div>'
                   f'{_chart(items, target)}</div>')
        if runs.path(run, "progression.gif").exists():
            out.append('<h2>Progression</h2><p class="sub">Every attempt that beat the best so far '
                       '(also saved as <code>progression.gif</code>).</p>'
                       '<figure style="max-width:800px"><img src="progression.gif" alt="progression"></figure>')

    # The vision model's reading of the reference.
    f = runs.path(run, "analysis.json")
    if f.exists():
        an = json.loads(f.read_text(encoding="utf-8"))
        keys = ("subject", "medium", "lighting", "camera", "palette", "tone and texture", "composition", "era and mood")
        try:
            guess = "; ".join(f"{m} ({pct}%)" for m, pct in scoring.medium_guess(ref))
        except Exception:
            guess = ""
        out.append('<h2>How the reference was read</h2><div class="card-box"><table>'
                   + (f"<tr><td>medium (scoring model)</td><td>{_e(guess)}</td></tr>" if guess else "")
                   + "".join(f"<tr><td>{k}</td><td>{_e(an[k])}</td></tr>" for k in keys if an.get(k))
                   + "</table></div>")

    out.append('<h2>Who did what</h2><p class="roles">'
               'Perplexity Portable Computer (PPLX 27B, local) ran the loop: it wrote every prompt, chose each change '
               'and its reason, and decided when to stop. A local vision model (Qwen, via llama.cpp) described the '
               'reference and wrote the critique of each attempt. ComfyUI rendered every image on this PC. '
               'Scores: SigLIP 2 and DINOv2 embeddings, palette and tone, color layout.</p>')
    data = {a["n"]: {"thumb": thumbs[a["n"]], "total": a["scores"]["total"], "model": a["model"],
                     "why": _e(a.get("reasoning", ""))[:240]} for a in items}
    out.append(f'<div id="tip"></div><script type="application/json" id="att-data">{json.dumps(data)}</script>'
               f"<script>{JS}</script></main>{theme.footer()}</body></html>")
    path = runs.path(run, "report.html")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(out), encoding="utf-8")
    tmp.replace(path)
    return str(path)
