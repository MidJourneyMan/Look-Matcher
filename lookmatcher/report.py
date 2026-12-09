"""One HTML page per run: reference and best match, the prompt, the journey round by round, the models.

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


def _why(a):
    text = a.get("reasoning", "")
    if text.startswith("Seed test"):
        return "Same prompt and settings, new seeds: the seed decides much of the layout."
    if text.startswith("Variant") and ". " in text:
        text = text.split(". ", 1)[1]
    return text


def _label(model):
    return config.models().get(model, {}).get("label", model)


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
document.querySelectorAll('[data-n]').forEach(el=>{
 const a=data[el.dataset.n]; if(!a) return;
 el.addEventListener('mousemove',e=>{tip.style.display='block';tip.style.left=Math.min(e.clientX+16,innerWidth-300)+'px';
  tip.style.top=Math.min(e.clientY+16,innerHeight-380)+'px';
  tip.innerHTML='<img src="'+a.thumb+'"><b>#'+el.dataset.n+' \u00b7 '+a.total.toFixed(1)+'</b> \u00b7 '+a.model+'<p>'+a.why+'</p>'});
 el.addEventListener('mouseleave',()=>{tip.style.display='none'});
});
document.querySelectorAll('.wipe').forEach(w=>{const t=w.querySelector('.top'),b=w.querySelector('.bar');
 const set=p=>{t.style.clipPath='inset(0 '+(100-p)+'% 0 0)';b.style.left=p+'%'};
 w.addEventListener('mousemove',e=>{const r=w.getBoundingClientRect();set(Math.max(0,Math.min(100,(e.clientX-r.left)/r.width*100)))});
 w.addEventListener('mouseleave',()=>set(0));});
const lb=document.getElementById('lb'),order=[...document.querySelectorAll('.jt[data-n]')].map(e=>e.dataset.n);let cur=-1;
const show=i=>{cur=(i+order.length)%order.length;const n=order[cur],a=data[n];
 document.getElementById('lbimg').src=a.img;
 document.getElementById('lbcap').innerHTML='<b>'+a.total.toFixed(1)+'</b> · #'+n+' · round '+a.round+' · '+a.model;
 document.getElementById('lbparts').innerHTML=Object.entries(a.parts).map(([k,v])=>'<div><span>'+(k==='composition'?'layout':k)+
  '</span><i><b style="width:'+v+'%"></b></i><em>'+Math.round(v)+'</em></div>').join('');
 document.getElementById('lbwhy').textContent=a.why;lb.hidden=false;tip.style.display='none'};
document.querySelectorAll('.jt[data-n]').forEach(el=>el.addEventListener('click',e=>{e.preventDefault();show(order.indexOf(el.dataset.n))}));
lb.addEventListener('click',()=>{lb.hidden=true});
addEventListener('keydown',e=>{if(lb.hidden)return;if(e.key==='Escape')lb.hidden=true;
 if(e.key==='ArrowRight')show(cur+1);if(e.key==='ArrowLeft')show(cur-1)});
document.querySelectorAll('[data-copy]').forEach(b=>b.addEventListener('click',()=>{
 navigator.clipboard.writeText(document.getElementById(b.dataset.copy).textContent);b.textContent='Copied'}));
"""


def _title(run):
    """The image's file name, or 'Pasted image' for the code-like names Perplexity gives pasted images."""
    import re
    name = Path(run["source"]).name
    return "Pasted image" if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.\w+", name) else name


def _lesson(summary):
    """The agent's summary without quoted prompts or score dumps, at most two sentences ('' if nothing is left)."""
    import re
    text = re.sub(r'["“][^"”]{60,}["”]', "", summary)          # a quoted prompt
    text = re.sub(r"\s*\((?:[^)]*\b(?:content|style|color|composition)\b[^)]*\d)[^)]*\)", "", text)  # (content 89.8, ...)
    text = re.sub(r"\s+([,.:;])", r"\1", re.sub(r"\s{2,}", " ", text))
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
    keep = [x for x in sentences if not re.match(r"(best match|winning prompt|the winning prompt)\b", x, re.I) and len(x) > 25]
    key = [x for x in keep if re.search(r"\b(key|biggest|lever|levers|made the difference|gap|worked|helped)\b", x, re.I)]
    text = (key or keep or [""])[0]
    return text if len(text) <= 240 else text[:text.rfind(" ", 0, 230)] + " …"


def _short(group, i, fresh=(), first=()):
    """Two or three words for what a round tried. `fresh`: the prompts the run's fresh looks offered;
    `first`: the vision model's first drafts."""
    models = {a["model"] for a in group}
    if any(a.get("reasoning", "").startswith("Seed test") for a in group):
        return f"{len(group)} seeds"
    prompts = {a["settings"]["prompt"] for a in group}
    if fresh and 2 * sum(1 for p in prompts if any(f in p for f in fresh)) >= len(prompts):
        return "fresh look"
    if first and 2 * sum(1 for p in prompts if any(f in p for f in first)) >= len(prompts):
        return "vision drafts"
    if len(models) > 1:
        return f"{len(models)} models"
    if len(group) > 1:
        return f"{len(group)} styles" if i == 1 else f"{len(group)} rewrites"
    return "first draft" if i == 1 else "1 change"


def _status(run, prog, best, done):
    """One line: where the run stands, and when it stops (or why it stopped)."""
    lim = run["limits"]
    minutes = ((run.get("finished") or time.time()) - run["created"]) / 60
    head = f'{prog["rounds_done"]} rounds · {prog["attempts_done"]} renders · {minutes:.0f} min'
    if done:
        why = run.get("stop_reason") or prog.get("should_stop") or "the agent judged it as close as it gets"
        return f"Finished · {head} · {why}"
    stall = prog.get("stall_in")  # counts the fresh looks a stuck run still gets
    if stall is None:
        stall = max(0, lim.get("stall_rounds", 99) - prog["rounds_since_best"])
    left = max(0, lim["minutes"] - prog["minutes_used"])
    first = (f"at least {lim['min_rounds'] - prog['rounds_done']} more rounds, then " if prog["rounds_done"] < lim["min_rounds"] else "")
    return (f"Round {prog['rounds_done']} of {lim['max_rounds']} · {head} · stops {first}at score {lim['target_score']}, "
            f"after {stall} more rounds without a gain, or in {left:.0f} min")


def _journey(run, best):
    """The run as one picture: a column per round, its renders stacked (model color on the left edge, the round's
    best first), the best-so-far line above, two words and the gain below."""
    groups = _groups(run)
    fresh = [p for x in run.get("fresh_looks", []) for p in x["prompts"]]
    colw, cols, pts, best_before = 92, [], [], None
    for i, g in enumerate(groups, 1):
        scored = sorted((a for a in g if a.get("scores")), key=lambda a: -a["scores"]["total"])
        top = scored[0]["scores"]["total"] if scored else None
        if top is None:
            gain, gcls = ("…" if any(a.get("state") in ("rendering", "queued") for a in g) else "failed"), "mid"
        elif best_before is None:
            gain, gcls = f"{top:.1f}", "up"
        elif top > best_before:
            gain, gcls = f"+{top - best_before:.1f}", "up"
        else:
            gain, gcls = "–", "mid"
        if top is not None:
            best_before = top if best_before is None else max(best_before, top)
        pts.append(best_before)
        cells = []
        for k, a in enumerate(scored):
            cls = "jt" + (" rb" if k == 0 else "") + (" best" if best and a["n"] == best["n"] else "")
            cells.append(f'<a class="{cls}" href="{_e(a["image"])}" data-n="{a["n"]}" style="border-left-color:{theme.model_color(a["model"])}">'
                         f'<img loading="lazy" src="{_thumb(run, a["image"])}" alt="#{a["n"]}"></a>')
        cells += ['<div class="jt ph"></div>' for a in g if not a.get("scores")]
        cols.append(f'<div class="jcol"><div class="jn">R{i}</div><div class="jcells">{"".join(cells)}</div>'
                    f'<div class="jk">{_e(_short(g, i, fresh, run.get("first_drafts") or ()))}</div><div class="jg {gcls}">{_e(gain)}</div></div>')
    vals = [v for v in pts if v is not None]
    spark = ""
    if vals:
        lo, hi = min(vals) - 2, max(vals) + 2
        y = lambda v: 20 + 44 * (1 - (v - lo) / (hi - lo))
        xy = [(colw * j + colw / 2, y(v), v) for j, v in enumerate(pts) if v is not None]
        path = f"M{xy[0][0]:.0f},{xy[0][1]:.1f}" + "".join(f"H{x:.0f}V{yy:.1f}" for x, yy, _ in xy[1:])
        dots = "".join(f'<circle cx="{x:.0f}" cy="{yy:.1f}" r="3"/>' for x, yy, _ in xy)
        # Each new best is labeled where it happened (not at the end of the line, which would point at the last round).
        labels, prev = "", None
        for x, yy, v in xy:
            if prev is None or v > prev:
                labels += f'<text x="{x:.0f}" y="{yy - 8:.1f}" text-anchor="middle">{v:.1f}</text>'
            prev = v
        spark = (f'<svg class="spark" width="{colw * len(pts)}" height="72" role="img" aria-label="best score so far, per round">'
                 f'<path d="{path}"/>{dots}{labels}</svg>')
    used = []
    for g in groups:
        for a in g:
            if a["model"] not in used:
                used.append(a["model"])
    legend = "".join(f'<span><i style="background:{theme.model_color(m)}"></i>{_e(_label(m))}</span>' for m in used)
    return (f'<h2>How it got there</h2><div class="legend">{legend}<span class="hint">hover a picture for the reason · '
            f'click to see it big</span></div><div class="journey"><div class="jin">{spark}<div class="jcols">{"".join(cols)}</div></div></div>')


def _model_bars(items, best):
    by = {}
    for a in items:
        by.setdefault(a["model"], []).append(a["scores"]["total"])
    rows = []
    for m, sc in sorted(by.items(), key=lambda kv: -max(kv[1])):
        win = best and m == best["model"]
        rows.append(f'<div class="mb{" win" if win else ""}"><span class="ml">{_e(_label(m))}</span>'
                    f'<span class="mbar"><i style="width:{max(sc):.0f}%;background:{theme.model_color(m)}"></i></span>'
                    f'<b>{max(sc):.1f}</b><span class="mn">{len(sc)}×</span></div>')
    untried = []
    try:
        from . import comfy
        untried = [m for m in config.models() if m not in by and not comfy.missing_files(m)]
    except Exception:
        pass
    note = f'<p class="sub">Not tried: {_e(", ".join(_label(m) for m in untried))}</p>' if untried else ""
    return f'<h2>Models</h2><div class="bars">{"".join(rows)}</div>{note}'


def build(run_id):
    run = runs.load(run_id)
    items = runs.scored(run)
    ref = runs.path(run, "reference.png")
    best = runs.best(run)
    prog = runs.progress(run)
    done = run["status"] == "done"
    thumbs = {a["n"]: _thumb(run, a["image"]) for a in items}
    _gif(run, items, ref)

    log = runs.path(run, "attempts.jsonl")
    last = max(run["created"], log.stat().st_mtime if log.exists() else 0)
    live = not done and theme.is_live(last)
    out = [theme.head(("LIVE · " if live else "") + f'{run["id"]} · Look Matcher', 15 if live else None, last)
           + "</head><body>" + theme.header(live=live) + "<main>",
           f'<h1>{_e(_title(run))}</h1><p class="status{" live" if live else ""}">{_e(_status(run, prog, best, done))}</p>']

    # Hero: the reference and the best match, big. Hover the best match to wipe to the reference.
    if best:
        s = best["scores"]["total"]
        out.append(
            '<div class="hero"><figure><img src="reference.png" alt="reference"><figcaption>Reference</figcaption></figure>'
            f'<figure class="best"><div class="wipe"><img src="{_e(best["image"])}" alt="best match">'
            '<img class="top" src="reference.png" alt="" style="clip-path:inset(0 100% 0 0)"><div class="bar" style="left:0"></div></div>'
            f'<figcaption><span class="score">{s:.1f}</span><span class="chip" style="border-color:{theme.model_color(best["model"])}">'
            f'{_e(_label(best["model"]))}</span><span class="verdict">{_e(scoring.verdict(s))} · hover to compare</span>'
            + (f'<span class="ba">first render {items[0]["scores"]["total"]:.1f} → {s:.1f} after {len(items)} renders</span>'
               if items and items[0]["n"] != best["n"] else "") + '</figcaption></figure></div>')
        st = best["settings"]
        loras = ", ".join(f'{l["name"]} {l.get("strength", 1)}' for l in best.get("loras") or [])
        bits = [f"seed {st.get('seed')}", f"{st.get('steps')} steps", f"CFG {st.get('cfg')}",
                f"{st.get('width')}×{st.get('height')}"] + ([loras] if loras else [])
        out.append(f'<div class="recipe"><div class="label-row">{"Prompt" if done else "Best prompt so far"} '
                   f'<button data-copy="prompt">Copy</button><span class="settings">{_e(" · ".join(bits))}</span></div>'
                   f'<pre id="prompt">{_e(st["prompt"])}</pre>'
                   + ('<p class="sub">In this folder: <code>recipe.json</code>, <code>best.png</code>, '
                      '<code>best_workflow_api.json</code> (ComfyUI: Workflow → Open).</p>' if done else "") + '</div>')
        lesson = _lesson(run.get("summary") or "")
        if lesson:
            out.append(f'<div class="lesson"><span>What made the difference</span><p>{_e(lesson)}</p></div>')
    else:
        out.append('<div class="hero"><figure><img src="reference.png" alt="reference"><figcaption>Reference</figcaption></figure></div>')

    if runs.attempts(run):
        out.append(_journey(run, best))
    if items:
        out.append(_model_bars(items, best))

    # Details, folded away.
    f = runs.path(run, "analysis.json")
    if f.exists():
        an = json.loads(f.read_text(encoding="utf-8"))
        keys = ("subject", "medium", "lighting", "camera", "palette", "tone and texture", "composition", "era and mood")
        out.append('<details class="more"><summary>How the reference was read</summary><table>'
                   + "".join(f"<tr><td>{k}</td><td>{_e(an[k])}</td></tr>" for k in keys if an.get(k)) + "</table></details>")
    out.append('<details class="more"><summary>Who did what</summary><p class="roles">'
               'Perplexity Portable Computer (PPLX 27B, local) ran the loop: it wrote every prompt, chose each change '
               'and its reason, picked the models and decided when to stop. A local vision model (Qwen 4, llama.cpp) '
               'described the reference and critiqued each render. ComfyUI rendered every image on this PC. Scores: '
               'SigLIP 2 and DINOv2 embeddings, color histograms, layout grid.</p></details>')

    rnd = {a["n"]: i for i, g in enumerate(_groups(run), 1) for a in g}
    data = {a["n"]: {"thumb": thumbs.get(a["n"]) or _thumb(run, a["image"]), "img": a["image"], "round": rnd.get(a["n"]),
                     "total": a["scores"]["total"], "model": _e(_label(a["model"])), "why": _why(a)[:900],
                     "parts": {k: a["scores"][k] for k in ("content", "style", "color", "composition")}}
            for a in runs.scored(run)}
    viewer = ('<div id="lb" hidden><div class="lbin"><figure><img src="reference.png" alt="reference">'
              '<figcaption>Reference</figcaption></figure><figure><img id="lbimg" alt="render"><figcaption id="lbcap">'
              '</figcaption><div id="lbparts"></div></figure></div><p id="lbwhy"></p><p class="lbnav">← → browse · Esc or click to close</p></div>')
    blob = json.dumps(data).replace("</", "<\\/")  # a "</script>" inside a reason must not end the block
    out.append(f'<div id="tip"></div>{viewer}<script type="application/json" id="att-data">'
               f'{blob}</script>'
               f"<script>{JS}</script></main>{theme.footer()}</body></html>")
    path = runs.path(run, "report.html")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(out), encoding="utf-8")
    tmp.replace(path)
    return str(path)
