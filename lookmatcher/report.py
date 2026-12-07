"""One HTML page per run: reference vs best, the convergence chart, every attempt, the recipe.

Written into the run folder after every attempt, so it is live while the run goes
(it reloads itself every 15 seconds until the run is done). Works offline.
"""
import html
import json
import time

from PIL import Image, ImageDraw, ImageFont

from . import config, runs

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
        canvas = Image.new("RGB", (side * 2 + 12, side + 44), (20, 20, 20))
        canvas.paste(ref_img, (0, 44))
        canvas.paste(im, (side + 12, 44))
        d = ImageDraw.Draw(canvas)
        d.text((8, 10), "reference", fill=(200, 200, 200), font=font)
        d.text((side + 20, 10), f"attempt {a['n']}   score {s:.1f}", fill=(255, 255, 255), font=font)
        frames.append(canvas)
    if frames:
        durations = [900] * (len(frames) - 1) + [2500]
        frames[0].save(runs.path(run, "progression.gif"), save_all=True, append_images=frames[1:],
                       duration=durations, loop=0, optimize=True)


CSS = """
.viz-root{color-scheme:light;--bg:#f6f6f4;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666;
 --line:#e2e2df;--series-1:#257de0;--series-2:#f47230;--accent:#257de0}
@media (prefers-color-scheme:dark){.viz-root{color-scheme:dark;--bg:#111;--surface-1:#191919;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--line:#2e2e2e;--series-1:#338ced;--series-2:#e76624;--accent:#338ced}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text-primary);
 font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:18px;margin:40px 0 12px}
.sub{color:var(--text-secondary);margin:0 0 24px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:0 0 24px}
.tile{background:var(--surface-1);border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.tile b{display:block;font-size:26px;font-variant-numeric:tabular-nums}.tile span{color:var(--text-secondary);font-size:13px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}
figure{margin:0;background:var(--surface-1);border:1px solid var(--line);border-radius:10px;padding:10px}
figure img{width:100%;display:block;border-radius:6px}figcaption{color:var(--text-secondary);font-size:13px;padding-top:6px}
.wipe{position:relative;overflow:hidden;border-radius:6px;cursor:ew-resize;user-select:none}
.wipe img{width:100%;display:block}.wipe .top{position:absolute;inset:0;clip-path:inset(0 50% 0 0)}
.wipe .bar{position:absolute;top:0;bottom:0;width:2px;background:#fff;left:50%;box-shadow:0 0 4px #000}
.card-box{background:var(--surface-1);border:1px solid var(--line);border-radius:10px;padding:16px}
.chart{width:100%;height:auto}.chart .grid{stroke:var(--line);stroke-width:1}
.chart .tick,.chart .axis{fill:var(--text-secondary);font-size:12px}.chart .label{fill:var(--text-primary);font-size:12px}
.chart .target{stroke:var(--text-secondary);stroke-dasharray:4 4;stroke-width:1}
.chart .best-line{fill:none;stroke:var(--series-2);stroke-width:2}
.chart .dot{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}.chart .dot.on{r:7}
.chart .hit{fill:transparent}
.legend{display:flex;gap:18px;color:var(--text-secondary);font-size:13px;margin:0 0 6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.legend i.l{border-radius:0;height:2px;width:16px;vertical-align:3px}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--line);border-radius:8px;
 padding:8px;width:240px;font-size:12px;box-shadow:0 4px 16px rgba(0,0,0,.25);display:none;z-index:5}
#tip img{width:100%;border-radius:4px}
.strip{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.att{background:var(--surface-1);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.att.best{outline:2px solid var(--accent)}.att img{width:100%;display:block}
.att .body{padding:10px 12px}.att .head{display:flex;justify-content:space-between;font-weight:600}
.att .delta{font-weight:400;color:var(--text-secondary);font-variant-numeric:tabular-nums}
.att .why{font-size:13px;margin:6px 0}.att details{font-size:12px;color:var(--text-secondary)}
.parts{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;font-size:11px;color:var(--text-secondary);margin-top:6px}
.parts b{display:block;color:var(--text-primary);font-size:13px;font-variant-numeric:tabular-nums}
pre{white-space:pre-wrap;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:12px;font-size:13px}
table{border-collapse:collapse;font-size:13px}td{padding:4px 16px 4px 0;vertical-align:top}td:first-child{color:var(--text-secondary)}
button{font:inherit;font-size:13px;padding:4px 10px;border-radius:6px;border:1px solid var(--line);
 background:var(--surface-1);color:var(--text-primary);cursor:pointer}
.roles{color:var(--text-secondary);font-size:13px}
@media (max-width:700px){.pair{grid-template-columns:1fr}}
"""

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

    head = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{"" if done else "<meta http-equiv=refresh content=15>"}'
            f'<title>Look Matcher · {_e(run["id"])}</title><style>{CSS}</style></head>'
            f'<body class="viz-root"><main>')
    state = "Finished" if done else "Running: this page reloads every 15 seconds"
    out = [head, f'<h1>Look Matcher</h1><p class="sub">{_e(run["id"])} · {state}</p>']

    minutes = ((run.get("finished") or time.time()) - run["created"]) / 60
    tiles = [("best score", f'{best["scores"]["total"]:.1f}' if best else "–"),
             ("attempts", str(len(items))), ("minutes", f"{minutes:.0f}"),
             ("best model", config.models().get(best["model"], {}).get("label", best["model"]) if best else "–")]
    out.append('<div class="tiles">' + "".join(f'<div class="tile"><b>{_e(v)}</b><span>{k}</span></div>'
                                                for k, v in tiles) + "</div>")
    if run.get("summary"):
        out.append(f'<div class="card-box"><b>What made the difference.</b> {_e(run["summary"])}</div>')

    # Reference vs best, side by side and as a wipe.
    if best:
        b_img = best["image"]
        out.append('<h2>Reference and best match</h2><div class="pair">'
                   f'<figure><img src="reference.png" alt="reference"><figcaption>Reference (the only input)</figcaption></figure>'
                   f'<figure><img src="{_e(b_img)}" alt="best attempt"><figcaption>Best: attempt {best["n"]} · '
                   f'score {best["scores"]["total"]:.1f}</figcaption></figure></div>'
                   '<h2>Wipe</h2><p class="sub">Move the mouse over the image: reference on the left, best match on the right.</p>'
                   f'<div class="card-box" style="max-width:720px"><div class="wipe"><img src="{_e(b_img)}" alt="">'
                   f'<img class="top" src="reference.png" alt=""><div class="bar"></div></div></div>')
    else:
        out.append(f'<h2>Reference</h2><figure style="max-width:480px"><img src="reference.png" alt="reference"></figure>')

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

    # Every attempt.
    out.append('<h2>Every attempt</h2><p class="sub">The agent\'s reason for each change, the scores, and the prompt.</p><div class="strip">')
    prev_best = None
    for a in runs.attempts(run):
        if not a.get("scores"):
            out.append(f'<div class="att" id="a{a["n"]}"><div class="body"><div class="head">#{a["n"]} '
                       f'<span class="delta">{_e(a.get("state"))}</span></div>'
                       f'<p class="why">{_e(a.get("error") or a.get("reasoning"))}</p></div></div>')
            continue
        s = a["scores"]
        delta = "" if prev_best is None else f'{s["total"] - prev_best:+.1f} vs best'
        prev_best = s["total"] if prev_best is None else max(prev_best, s["total"])
        crit = (a.get("critique") or {}).get("biggest gap", "")
        cls = "att best" if best and a["n"] == best["n"] else "att"
        loras = ", ".join(f'{l["name"]} {l.get("strength", 1)}' for l in a.get("loras") or [])
        st = a["settings"]
        out.append(
            f'<div class="{cls}" id="a{a["n"]}"><a href="{_e(a["image"])}"><img loading="lazy" src="{thumbs[a["n"]]}" alt="attempt {a["n"]}"></a>'
            f'<div class="body"><div class="head">#{a["n"]} · {s["total"]:.1f}<span class="delta">{delta}</span></div>'
            f'<div class="parts">' + "".join(f'<span><b>{s[k]:.0f}</b>{k}</span>' for k in ("content", "style", "color", "composition"))
            + f'</div><p class="why">{_e(a.get("reasoning"))}</p>'
            f'<details><summary>prompt and settings</summary><p>{_e(st["prompt"])}</p>'
            f'<p>{_e(config.models().get(a["model"], {}).get("label", a["model"]))} · seed {st.get("seed")} · '
            f'{st.get("steps")} steps · CFG {st.get("cfg")} · {_e(st.get("sampler"))}/{_e(st.get("scheduler"))} · '
            f'{st.get("width")}×{st.get("height")}{" · " + _e(loras) if loras else ""}</p>'
            + (f'<p>Critique: {_e(crit)}</p>' if crit else "") + "</details></div></div>")
    out.append("</div>")

    # Recipe.
    if best:
        st = best["settings"]
        loras = best.get("loras") or []
        rows = [("model", config.models().get(best["model"], {}).get("label", best["model"])),
                ("seed", st.get("seed")), ("steps", st.get("steps")), ("CFG", st.get("cfg")),
                ("sampler", f'{st.get("sampler")} / {st.get("scheduler")}'), ("size", f'{st.get("width")} × {st.get("height")}'),
                ("LoRAs", ", ".join(f'{l["name"]} at {l.get("strength", 1)}' for l in loras) or "none")]
        files = ("Files in this folder: <code>recipe.json</code>, <code>best.png</code>, "
                 "<code>best_workflow_api.json</code> (load it in ComfyUI: Workflow → Open)." if done else
                 "The recipe files are written when the run finishes.")
        out.append('<h2>Recipe</h2><div class="card-box"><p><b>Prompt</b> <button data-copy="prompt">Copy</button></p>'
                   f'<pre id="prompt">{_e(st["prompt"])}</pre><table>'
                   + "".join(f"<tr><td>{k}</td><td>{_e(v)}</td></tr>" for k, v in rows)
                   + f'</table><p class="sub" style="margin-top:12px">{files}</p></div>')

    # The vision model's reading of the reference.
    f = runs.path(run, "analysis.json")
    if f.exists():
        an = json.loads(f.read_text(encoding="utf-8"))
        keys = ("subject", "medium", "lighting", "camera", "palette", "tone and texture", "composition", "era and mood")
        out.append('<h2>How the reference was read</h2><div class="card-box"><table>'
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
               f"<script>{JS}</script></main></body></html>")
    path = runs.path(run, "report.html")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(out), encoding="utf-8")
    tmp.replace(path)
    return str(path)
