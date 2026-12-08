"""The look of every Look Matcher page, in the house language of julienai.art.

Black ground, white ink, hot magenta as punctuation, sharp corners, mono for labels and numbers.
Self-contained: nothing is loaded from any website, every page works offline. The run report and
the index page both build their header, footer and styles here, so they cannot drift apart.
"""
import html
from urllib.parse import quote

ACCENT = "#f526c9"
# One fixed color per image model, in config order (checked for dark-surface contrast and colorblind separation of
# neighbours). Magenta stays reserved for "best". Every picture is also labeled, so color is never the only clue.
MODEL_COLORS = {"krea2_turbo": "#338ced", "minimax_h3_image": "#e76624", "anima": "#00a888",
                "flux3_klein": "#d28e05", "moss_image": "#9887ef", "ideogram4": "#0aac23"}


def model_color(model):
    return MODEL_COLORS.get(model, "#8d8a92")
HOME = "https://julienai.art"
TAGLINE = "Drop an image · get the prompt and the model that give you the closest result"

_e = lambda x: html.escape(str(x if x is not None else ""))


def logo_svg(size=40):
    """The mark: two overlapping frames (the reference and its match) on the house tile."""
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64' width='{size}' height='{size}' "
            "role='img' aria-label='Look Matcher'><rect width='64' height='64' rx='14' fill='#050305'/>"
            f"<rect x='12' y='14' width='26' height='26' fill='none' stroke='#efece7' stroke-width='4'/>"
            f"<rect x='26' y='24' width='26' height='26' fill='{ACCENT}' fill-opacity='.85'/></svg>")


IDLE_MINUTES = 10  # a live page stops reloading after this long without anything new


def is_live(last_activity):
    """True while something happened in the last IDLE_MINUTES (a run that was never finished goes quiet)."""
    import time
    return last_activity is not None and time.time() - last_activity < IDLE_MINUTES * 60


def head(title, refresh=None, last_activity=None):
    """`refresh` seconds: reload while live. The page checks the time itself, so an open tab stops
    reloading once nothing new has happened for IDLE_MINUTES, even if the run was never finished."""
    reload = ""
    if refresh and last_activity:
        reload = ("<script>(()=>{const quiet=Date.now()-%d>%d;"
                  "if(!quiet){setTimeout(()=>location.reload(),%d);return}"
                  "addEventListener('DOMContentLoaded',()=>{const l=document.querySelector('.tagline .live');"
                  "if(l)l.textContent='○ paused: nothing new for %d minutes · reload the page to check again · '})})()</script>"
                  % (int(last_activity * 1000), IDLE_MINUTES * 60000, int(refresh * 1000), IDLE_MINUTES))
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>" + reload
            + f"<title>{_e(title)}</title>"
            f"<link rel='icon' href=\"data:image/svg+xml,{quote(logo_svg(64))}\">"
            f"<style>{CSS}</style>")


def header(tagline=TAGLINE, live=False):
    dot = "<span class='live'>● live · this page reloads by itself</span> · " if live else ""
    return ("<header><div class='header-content'><div class='logo'>Look Matcher</div>"
            f"<nav class='home-links'><a href='{HOME}'>julienai.art</a></nav>"
            f"<div class='tagline'>{dot}{_e(tagline)}</div></div></header>"
            "<button class='totop' type='button' title='Back to top' hidden>↑ Top</button>"
            "<script>(()=>{const b=document.querySelector('.totop');"
            "addEventListener('scroll',()=>{b.hidden=scrollY<500},{passive:true});"
            "b.addEventListener('click',()=>scrollTo({top:0,behavior:'smooth'}))})()</script>")


def footer():
    return ("<footer><div class='footer-runs'>Everything ran on this PC · decisions by Perplexity Portable Computer "
            "(PPLX 27B, local) · vision by Qwen 4 (local) · rendering in ComfyUI · scores by SigLIP 2 and DINOv2</div>"
            f"<div class='footer-links'><a href='{HOME}'>julienai.art</a></div></footer>")


CSS = """
*,*::before,*::after{box-sizing:border-box}
:root{--paper:#050305;--ink:#efece7;--accent:#f526c9;--accent-deep:#af1954;--mid:#8d8a92;--hairline:#2a2127;--field:#161014;
  --on-accent:#0a0208;--note:#6a9bbf;--warn:#c9a15a;
  --font-sans:system-ui,"Segoe UI","Helvetica Neue",Arial,sans-serif;--mono:ui-monospace,"Cascadia Mono","Consolas",monospace;
  --bg:var(--paper);--surface-1:var(--field);--line:var(--hairline);--text-primary:var(--ink);--text-secondary:var(--mid);
  --series-1:var(--note);--series-2:var(--accent)}
html{background:var(--paper);color-scheme:dark;font-size:16px}
body{margin:0;font-family:var(--font-sans);background:var(--paper);color:var(--ink);line-height:1.5;-webkit-font-smoothing:antialiased}
::selection{background:var(--accent);color:var(--on-accent)}
a{color:var(--ink);text-decoration:underline;text-underline-offset:3px}
a:hover{color:var(--accent);text-decoration-color:var(--accent)}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}

header{position:sticky;top:0;z-index:100;background:var(--paper);border-bottom:1px solid var(--hairline)}
.header-content{max-width:1280px;margin:0 auto;padding:20px 20px 14px;display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.logo{font-size:clamp(24px,3.2vw,36px);font-weight:900;text-transform:uppercase;letter-spacing:-.035em;line-height:.85;
  background:linear-gradient(100deg,#f526c9 0%,#e0338c 55%,#af1954 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.home-links{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.12em}
.tagline{flex-basis:100%;font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.12em;color:var(--mid)}
.tagline .live{color:var(--accent)}
@media (prefers-reduced-motion:no-preference){@supports (animation-timeline:scroll()){
  .logo{animation:logo-shrink linear both;animation-timeline:scroll();animation-range:0 120px}
  .header-content{animation:header-shrink linear both;animation-timeline:scroll();animation-range:0 120px}
  .tagline{animation:tagline-shrink linear both;animation-timeline:scroll();animation-range:0 120px}}}
@keyframes logo-shrink{to{font-size:17px}}
@keyframes header-shrink{to{padding-top:10px;padding-bottom:10px}}
@keyframes tagline-shrink{to{opacity:0;height:0;overflow:hidden}}
.totop{position:fixed;right:16px;bottom:16px;z-index:90;background:var(--field);border:1px solid var(--hairline);color:var(--mid);
  font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;padding:.5rem .8rem;cursor:pointer}
.totop:hover{border-color:var(--accent);color:var(--accent)}

main{max-width:1280px;margin:0 auto;padding:24px 20px 48px}
h1{font-size:1.6rem;font-weight:800;margin:0 0 .2rem;line-height:1.2}
.sub{font-family:var(--mono);font-size:12px;color:var(--mid);margin:0 0 1rem}
main h2{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.14em;color:var(--mid);
  margin:2.4rem 0 .75rem;padding-bottom:.4rem;border-bottom:1px solid var(--hairline)}
code{font-family:var(--mono);font-size:.78rem;background:var(--paper);padding:.1rem .35rem;color:var(--accent)}

.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:.75rem;margin:1rem 0 .5rem}
.tile{background:var(--field);border:1px solid var(--hairline);padding:.85rem 1rem;text-align:center;display:flex;flex-direction:column-reverse}
.tile b{font-family:var(--mono);font-size:1.1rem;font-weight:700;word-break:break-word}
.tile span{font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid);margin-bottom:.25rem}
.tile.key b{color:var(--accent);font-size:1.6rem}
.card-box{background:var(--field);border:1px solid var(--hairline);padding:20px 24px}
.card-box.lead{border-left:2px solid var(--accent);line-height:1.6}
.card-box.lead b{font-family:var(--mono);font-size:11px;text-transform:uppercase;letter-spacing:.1em;color:var(--accent);display:block;margin-bottom:.3rem}

.pair{display:grid;grid-template-columns:1fr 1fr;gap:.75rem}
figure{margin:0;background:var(--field);border:1px solid var(--hairline);padding:10px}
figure img{width:100%;display:block}
figcaption{font-family:var(--mono);font-size:11px;color:var(--mid);padding-top:8px;letter-spacing:.04em}
figure.best{border-left:2px solid var(--accent)}figure.best figcaption b{color:var(--accent)}
.wipe{position:relative;overflow:hidden;cursor:ew-resize;user-select:none}
.wipe img{width:100%;display:block}.wipe .top{position:absolute;inset:0;clip-path:inset(0 50% 0 0)}
.wipe .bar{position:absolute;top:0;bottom:0;width:2px;background:var(--accent);left:50%}
.wipe .lbl{position:absolute;top:8px;background:rgba(5,3,5,.8);font-family:var(--mono);font-size:10px;font-weight:700;
  text-transform:uppercase;letter-spacing:.08em;padding:.2rem .45rem;color:var(--ink)}
.wipe .lbl.l{left:8px}.wipe .lbl.r{right:8px;color:var(--accent)}

.chart{width:100%;height:auto}.chart .grid{stroke:var(--hairline);stroke-width:1}
.chart .tick,.chart .axis{fill:var(--mid);font-size:11px;font-family:var(--mono)}
.chart .label{fill:var(--accent);font-size:12px;font-family:var(--mono);font-weight:700}
.chart .target{stroke:var(--mid);stroke-dasharray:4 4;stroke-width:1}
.chart .best-line{fill:none;stroke:var(--accent);stroke-width:2}
.chart .dot{fill:var(--note);stroke:var(--field);stroke-width:2}.chart .dot.on{r:7;fill:var(--ink)}
.chart .hit{fill:transparent;cursor:pointer}
.legend{display:flex;gap:18px;font-family:var(--mono);font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--mid);margin:0 0 6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.legend i.l{border-radius:0;height:2px;width:16px;vertical-align:3px}
#tip{position:fixed;pointer-events:none;background:var(--field);border:1px solid var(--accent);padding:8px;width:280px;
  font-size:12px;display:none;z-index:5;color:var(--mid)}
#tip img{width:100%;display:block;margin-bottom:6px}#tip b{font-family:var(--mono);color:var(--ink)}

.strip{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:.75rem}
.att{background:var(--field);border:1px solid var(--hairline)}
.att.best{border-left:2px solid var(--accent)}.att.best .head{color:var(--accent)}
.att img{width:100%;display:block}
.att .body{padding:10px 12px}
.att .head{display:flex;justify-content:space-between;font-family:var(--mono);font-weight:700}
.att .delta{font-weight:400;font-size:11px;color:var(--mid)}.att .delta.up{color:var(--accent)}
.att .reads{font-family:var(--mono);font-size:10px;color:var(--mid);margin-top:6px;letter-spacing:.02em}
.att .reads.off{color:var(--warn)}
.att .model-tag{font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--note);margin-top:4px}
.att .why{font-size:.8rem;color:var(--ink);margin:6px 0;line-height:1.45}
.att details{font-size:.75rem;color:var(--mid)}
details summary{cursor:pointer;font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid);margin:.4rem 0}
details summary:hover{color:var(--accent)}
.parts{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;font-family:var(--mono);font-size:9px;text-transform:uppercase;letter-spacing:.06em;color:var(--mid);margin-top:6px}
.parts b{display:block;color:var(--ink);font-size:13px;letter-spacing:0}

pre{white-space:pre-wrap;background:var(--paper);border:1px solid var(--hairline);padding:12px;font-family:var(--mono);font-size:12.5px;color:var(--ink)}
table{border-collapse:collapse;width:100%;font-size:.85rem}
td{padding:.5rem .75rem .5rem 0;border-bottom:1px solid var(--hairline);vertical-align:top}
td:first-child{font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid);width:12rem}
button{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;padding:.35rem .7rem;
  background:var(--field);border:1px solid var(--hairline);color:var(--mid);cursor:pointer;margin-left:.5rem}
button:hover{border-color:var(--accent);color:var(--accent)}
.label-row{display:flex;align-items:center;font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid)}
.now{border-left:2px solid var(--accent);margin:1rem 0 .75rem;padding:14px 20px}
.now-title{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.12em;color:var(--accent);margin-bottom:.4rem}
.now div:not(.now-title){display:grid;grid-template-columns:9rem 1fr;gap:.75rem;padding:.3rem 0;border-top:1px solid var(--hairline)}
.now span{font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid);padding-top:2px}
.now b{font-weight:500;font-size:.9rem;line-height:1.45}
.plan{list-style:none;display:flex;flex-wrap:wrap;gap:.4rem;padding:0;margin:.4rem 0 0}
.plan li{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;padding:.5rem .8rem;
  background:var(--field);border:1px solid var(--hairline);color:var(--mid)}
.plan li i{font-style:normal;margin-right:.4rem}
.plan li.done{color:var(--ink)}.plan li.done i{color:var(--mid)}
.plan li.now{color:var(--on-accent);background:var(--accent);border-color:var(--accent)}
.plan li.later{opacity:.5}.plan li.skip{opacity:.6}
.round{background:var(--field);border:1px solid var(--hairline);padding:14px 18px;margin-bottom:.75rem}
.round .rh{font-weight:700;font-size:1rem}.round .rh span{font-family:var(--mono);font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);margin-right:.8rem}
.round .rwhy{font-size:.85rem;color:var(--mid);margin:.4rem 0 .7rem;line-height:1.5}
.round .rcells{display:flex;flex-wrap:wrap;gap:.6rem}
.round .rc{width:150px;padding:0;background:none;border:0}
.round .rc img{width:150px;display:block;border:1px solid var(--hairline)}
.round .rc.best img{border:2px solid var(--accent)}
.round .rc figcaption{font-size:11px;padding-top:4px;line-height:1.4}.round .rc figcaption b{font-size:14px;color:var(--ink)}
.round .rc.best figcaption b{color:var(--accent)}
.round .rc details{font-family:var(--font-sans);font-size:11px;color:var(--mid);letter-spacing:0}
.round .rc .ph{width:150px;height:200px;display:flex;align-items:center;justify-content:center;border:1px dashed var(--hairline);color:var(--mid);font-family:var(--mono);font-size:11px}
.round .rres{font-family:var(--mono);font-size:12px;font-weight:700;margin-top:.6rem;letter-spacing:.04em}
.round .rres.up{color:var(--accent)}.round .rres.mid{color:var(--mid)}
.status{font-family:var(--mono);font-size:12px;color:var(--mid);margin:.2rem 0 1.2rem;letter-spacing:.02em}
.status.live{color:var(--ink)}.status.live::before{content:"● ";color:var(--accent)}
.hero{display:grid;grid-template-columns:1fr 1fr;gap:.75rem;max-width:1100px}
.hero figure{padding:0;border:0;background:none}.hero img{width:100%;display:block}
.hero figcaption{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;padding-top:.5rem}
.hero .score{font-family:var(--mono);font-size:2rem;font-weight:700;color:var(--accent);line-height:1}
.hero .chip{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;border:1px solid;border-left-width:4px;padding:.2rem .5rem;color:var(--ink)}
.hero .verdict{font-size:.8rem;color:var(--mid)}
.legend .hint{margin-left:auto;text-transform:none;letter-spacing:0;font-size:11px}
.journey{overflow-x:auto;background:var(--field);border:1px solid var(--hairline);padding:12px 14px 10px}
.journey .jin{width:max-content}
.spark path{fill:none;stroke:var(--accent);stroke-width:2}.spark circle{fill:var(--accent)}
.spark text{fill:var(--accent);font-family:var(--mono);font-size:12px;font-weight:700}
.jcols{display:flex}
.jcol{width:92px;display:flex;flex-direction:column;align-items:center}
.jn{font-family:var(--mono);font-size:10px;font-weight:700;color:var(--mid);letter-spacing:.08em;margin-bottom:4px}
.jcells{display:flex;flex-direction:column;gap:4px;align-items:center;min-height:90px}
.jt{display:block;width:62px;border-left:4px solid;opacity:.55;transition:opacity .15s}
.jt img{width:100%;display:block}
.jt.rb{width:74px;opacity:1}.jt:hover{opacity:1}
.jt.best{outline:2px solid var(--accent);outline-offset:1px}
.jt.ph{height:90px;border:1px dashed var(--hairline)}
.jk{font-family:var(--mono);font-size:10px;color:var(--mid);margin-top:6px;text-align:center;line-height:1.3}
.jg{font-family:var(--mono);font-size:13px;font-weight:700}.jg.up{color:var(--accent)}.jg.mid{color:var(--mid)}
.bars{display:flex;flex-direction:column;gap:.35rem;max-width:720px}
.mb{display:grid;grid-template-columns:11rem 1fr 3.5rem 2.5rem;align-items:center;gap:.6rem;font-size:.85rem}
.mb .ml{font-family:var(--mono);font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em}
.mb .mbar{height:10px;background:var(--paper);border:1px solid var(--hairline)}.mb .mbar i{display:block;height:100%}
.mb b{font-family:var(--mono)}.mb.win b{color:var(--accent)}.mb .mn{font-family:var(--mono);font-size:11px;color:var(--mid)}
details.summary,details.more{margin-top:1rem}details.summary p,details.more p{color:var(--mid);font-size:.85rem;line-height:1.6;max-width:900px}
#tip p{margin:.3rem 0 0;font-size:11px;line-height:1.4}
.recipe .settings{margin-left:auto;font-family:var(--mono);font-size:11px;color:var(--mid);text-transform:none;letter-spacing:0}
@media (max-width:700px){.hero{grid-template-columns:1fr}}
#lb{position:fixed;inset:0;z-index:200;background:rgba(5,3,5,.96);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;cursor:zoom-out}
#lb[hidden]{display:none}
#lb .lbin{display:flex;gap:16px;justify-content:center;max-width:96vw}
#lb figure{margin:0;padding:0;border:0;background:none}
#lb img{max-height:78vh;max-width:46vw;display:block;object-fit:contain}
#lb figcaption{font-family:var(--mono);font-size:12px;color:var(--mid);padding-top:6px}#lb figcaption b{color:var(--accent);font-size:16px}
#lbparts{display:grid;gap:3px;margin-top:6px;max-width:360px}
#lbparts div{display:grid;grid-template-columns:5.5rem 1fr 2rem;align-items:center;gap:6px;font-family:var(--mono);font-size:10px;color:var(--mid);text-transform:uppercase;letter-spacing:.06em}
#lbparts i{display:block;height:6px;background:var(--paper);border:1px solid var(--hairline)}#lbparts b{display:block;height:100%;background:var(--note)}
#lbparts em{font-style:normal;color:var(--ink);text-align:right}
.hero .ba{flex-basis:100%;font-family:var(--mono);font-size:12px;color:var(--mid)}
.ba img{height:96px;border:1px solid var(--hairline)}.ba b{color:var(--ink);font-size:14px}.ba b.acc{color:var(--accent)}
.ba .arrow{font-size:18px;color:var(--accent)}
.lesson{margin:1.6rem 0 .4rem;max-width:900px}
.lesson span{font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.12em;color:var(--accent)}
.lesson p{margin:.3rem 0 0;font-size:.92rem;line-height:1.6}
.lesson details{display:inline}.lesson details summary{display:inline;margin:0;font-size:10px}
#lbwhy{max-width:1000px;color:var(--ink);font-size:.85rem;line-height:1.5;margin:10px 0 0;text-align:center}
#lb .lbnav{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--mid);margin-top:6px}
.recipe{margin:1.6rem 0 .4rem}
.recipe pre{font-size:14px;line-height:1.6;margin:.5rem 0 1rem}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:.5rem}
.kv div{border:1px solid var(--hairline);padding:.5rem .7rem;background:var(--paper)}
.kv span{display:block;font-family:var(--mono);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--mid)}
.kv b{font-family:var(--mono);font-size:.85rem;font-weight:600;word-break:break-word}
.roles{color:var(--mid);font-size:.85rem;line-height:1.6}

footer{max-width:1280px;margin:0 auto;padding:24px 20px;border-top:1px solid var(--hairline);font-family:var(--mono);font-size:11px;color:var(--mid);line-height:2}
.footer-runs{text-transform:uppercase;letter-spacing:.1em}
.footer-links{font-weight:700;text-transform:uppercase;letter-spacing:.12em}
::-webkit-scrollbar{width:6px;height:6px}::-webkit-scrollbar-track{background:var(--paper)}
::-webkit-scrollbar-thumb{background:var(--hairline)}::-webkit-scrollbar-thumb:hover{background:var(--mid)}
@media (max-width:700px){.pair{grid-template-columns:1fr}.header-content{padding:12px 16px}main{padding:16px 16px 40px}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{transition:none!important;animation:none!important}}
"""
