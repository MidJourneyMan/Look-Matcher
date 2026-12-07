"""One index page for a folder of reference images: every run, grouped by subfolder (for example by style).

Written to runs/index_<folder>.html. Uses the latest run of each image found under the folder.
"""
import json
import statistics
import time
from pathlib import Path

from . import config, report, runs, theme

_e = report._e


def _runs_for(folder):
    folder = Path(folder).resolve()
    latest = {}
    for d in config.runs_dir().iterdir():
        f = d / "run.json"
        if not f.is_file():
            continue
        try:
            run = json.loads(f.read_text(encoding="utf-8"))
            src = Path(run.get("source", "")).resolve()
        except (OSError, ValueError):
            continue
        if folder in src.parents and (src not in latest or run["created"] > latest[src]["created"]):
            latest[src] = run
    return folder, latest


def _row(run):
    done = runs.scored(run)
    b = runs.best(run)
    out = {"run": run, "status": run["status"], "rounds": len(done),
           "minutes": round(((run.get("finished") or run.get("last_activity") or run["created"]) - run["created"]) / 60, 1),
           "first": done[0]["scores"]["total"] if done else None, "best": b["scores"]["total"] if b else None,
           "parts": {k: b["scores"][k] for k in ("content", "style", "color", "composition")} if b else None,
           "ref": f"{run['id']}/{report._thumb(run, 'reference.png')}",
           "img": f"{run['id']}/{report._thumb(run, b['image'])}" if b else None,
           "prompt": b["settings"]["prompt"] if b else ""}
    return out


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 1) if xs else None


def _fmt(x):
    return "–" if x is None else f"{x:.1f}"


CSS_EXTRA = """
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:.75rem}
.item{background:var(--field);border:1px solid var(--hairline)}
.item.hit{border-left:2px solid var(--accent)}
.item .two{display:grid;grid-template-columns:1fr 1fr;gap:2px}.item .two img{width:100%;aspect-ratio:1;object-fit:cover;display:block}
.item .body{padding:8px 12px 10px;font-size:.8rem}
.item .head{display:flex;justify-content:space-between;font-family:var(--mono);font-weight:700}
.item.hit .head span{color:var(--accent)}
.item .meta{font-family:var(--mono);font-size:11px;color:var(--mid)}
table.sum td,table.sum th{padding:.5rem .9rem .5rem 0;text-align:right;font-family:var(--mono);font-size:12px;border-bottom:1px solid var(--hairline);width:auto}
table.sum th{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid)}
table.sum td:first-child,table.sum th:first-child{text-align:left}table.sum td:first-child{color:var(--ink);font-size:12px}
.sbar{display:inline-block;height:6px;background:var(--accent);vertical-align:1px}
.pill{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--accent);border:1px solid var(--accent);padding:0 6px}
"""


def _last_activity(run):
    log = runs.path(run, "attempts.jsonl")
    return max(run["created"], log.stat().st_mtime if log.exists() else 0)


def build_index(folder):
    folder, found = _runs_for(folder)
    groups = {}
    for src, run in sorted(found.items()):
        rel = src.parent.relative_to(folder)
        groups.setdefault(str(rel) if str(rel) != "." else folder.name, []).append(_row(run))
    rows = [r for g in groups.values() for r in g]
    finished = [r for r in rows if r["best"] is not None]
    target = config.load()["match"]["target_score"]

    summary = []
    for name, g in groups.items():
        best = _mean(r["best"] for r in g)
        summary.append(
            f"<tr><td>{_e(name.replace('_', ' '))}</td><td>{len(g)}</td><td>{_fmt(_mean(r['first'] for r in g))}</td>"
            f"<td>{_fmt(best)}</td><td>{_fmt(_mean((r['best'] - r['first']) if r['best'] is not None else None for r in g))}</td>"
            f"<td>{_fmt(_mean(r['rounds'] for r in g))}</td>"
            + "".join(f"<td>{_fmt(_mean(r['parts'][k] for r in g if r['parts']))}</td>"
                      for k in ("content", "style", "color", "composition"))
            + f"<td style='text-align:left'><span class='sbar' style='width:{(best or 0) * 1.6:.0f}px'></span></td></tr>")

    sections = []
    for name, g in groups.items():
        cards = []
        for r in g:
            st = "" if r["status"] == "done" else (f" <span class='pill'>{_e(r['status'])}</span>"
                                                   if theme.is_live(_last_activity(r["run"])) else "")
            img = f"<img src='{r['img']}' alt='best match' loading='lazy'>" if r["img"] else "<div></div>"
            cards.append(
                f"<div class='item{' hit' if r['best'] is not None and r['best'] >= target else ''}'><div class='two'><img src='{r['ref']}' alt='reference' loading='lazy'>{img}</div>"
                f"<div class='body'><div class='head'><a href='{r['run']['id']}/report.html'>{_e(Path(r['run']['source']).name)}</a>"
                f"<span>{_fmt(r['best'])}</span></div>"
                f"<div class='meta'>first {_fmt(r['first'])} · {r['rounds']} rounds · {r['minutes']} min{st}</div></div></div>")
        sections.append(f"<h2>{_e(name.replace('_', ' '))}</h2><div class='grid'>{''.join(cards)}</div>")

    tiles = [("images", len(rows)), ("finished", len(finished)),
             ("avg first score", _fmt(_mean(r["first"] for r in rows))),
             ("avg best score", _fmt(_mean(r["best"] for r in rows))),
             (f"reached {target}", sum(1 for r in finished if r["best"] >= target)),
             ("avg rounds", _fmt(_mean(r["rounds"] for r in rows)))]
    last = max((_last_activity(r["run"]) for r in rows if r["status"] != "done"), default=None)
    live = theme.is_live(last)
    page = f"""{theme.head(f'{folder.name} · Look Matcher', 60 if live else None, last)}<style>{CSS_EXTRA}</style></head>
<body>{theme.header(live=live)}<main>
<h1>{_e(folder.name)}</h1>
<p class="sub">{len(rows)} reference images from {_e(str(folder))}. Left: reference. Right: best match. Score 0–100.
Updated {time.strftime('%Y-%m-%d %H:%M')}.</p>
<div class="tiles">{''.join(f'<div class="tile{" key" if k == "avg best score" else ""}"><b>{v}</b><span>{_e(k)}</span></div>' for k, v in tiles)}</div>
<h2>By group</h2><div class="card-box" style="overflow-x:auto"><table class="sum">
<tr><th>group</th><th>images</th><th>first</th><th>best</th><th>gain</th><th>rounds</th>
<th>content</th><th>style</th><th>color</th><th>composition</th><th style='text-align:left'>best score</th></tr>
{''.join(summary)}</table></div>
{''.join(sections)}
</main>{theme.footer()}</body></html>"""
    out = config.runs_dir() / f"index_{folder.name}.html"
    out.write_text(page, encoding="utf-8")
    return str(out)
