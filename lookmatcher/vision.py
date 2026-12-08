"""The local vision model (Qwen via llama.cpp's llama-server): describes a look, explains differences."""
import base64
import io
import json
import shutil
import subprocess
import sys
import time
import urllib.request

from PIL import Image

from . import config

DESCRIBE = """Describe how to recreate the look of this image with a text-to-image model. Be specific and concrete.
Answer with exactly these lines:
SUBJECT: what is shown, in one or two sentences. For a person or creature, also say what is on the head (bald, hair, hat, hood, helmet) and what the face looks like
MEDIUM: first say what you see up close: drawn outlines around shapes (ink or pen lines)? hatching? flat or shaded color? visible brush strokes? photographic detail? Then name the medium: photo, film photo, 3D render, digital painting, oil painting, watercolor, comic or graphic-novel ink illustration with flat colors, anime, vector illustration, ink drawing, print (woodblock, screen print, etching), pixel art, etc., and how sure you are
LIGHTING: direction, hardness, color temperature, key light sources
CAMERA: focal length guess, depth of field, camera angle, distance (or the drawing's point of view)
PALETTE: the main colors, by name
TONE AND TEXTURE: contrast, saturation, grain or noise, sharpness, brush or line quality
COMPOSITION: framing, where the subject sits, negative space
LAYOUT: where things are, as on a 3x3 grid: what fills the left, center and right, what is at the top and bottom, how high the horizon is, the biggest shapes and how much of the frame they take. Say whether it is symmetric or not. Describe what you see, not what is usual for this kind of picture.
ERA AND MOOD: period feel and mood, if any
PROMPT: one prompt of 50 to 100 words that would recreate this image, including where the main elements are"""

CRITIQUE = """Image 1 is the REFERENCE. Image 2 is an ATTEMPT to recreate its look with a text-to-image model.
Compare them. Answer with exactly these lines:
MATCHES: what already matches well (short)
SUBJECT: differences in what is shown (or "same")
MEDIUM: differences in medium: drawn outlines or not, hatching, flat or shaded color, brush strokes, photo or drawn (or "same")
LIGHTING: differences in light (or "same")
COLOR: differences in colors, saturation, warmth (or "same")
CAMERA: differences in framing, angle, lens, depth of field (or "same")
LAYOUT: differences in where things are and how big they are: left/right, top/bottom, horizon height (or "same")
TEXTURE: differences in grain, sharpness, detail (or "same")
NOT IN REFERENCE: objects, creatures or clothing the attempt shows that the reference does NOT have, as a short comma-separated list of nouns (for example "hood, crow, moon"), or "none"
BIGGEST GAP: the one difference that matters most
CHANGES: the two prompt changes most likely to close the gap, as concrete words to add or remove"""


class VisionError(RuntimeError):
    pass


def _cfg():
    return config.load()["vision"]


def _base():
    return f"http://127.0.0.1:{_cfg()['port']}"


def _log_path():
    return config.runs_dir() / "vision_server.log"


def _pid_path():
    return config.runs_dir() / "vision_server.pid"


def ready():
    try:
        with urllib.request.urlopen(_base() + "/health", timeout=3) as r:
            return b"ok" in r.read()
    except Exception:
        return False


def _free_vram_gb():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    out = subprocess.run([exe, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout.split()
    return int(out[0]) / 1024 if out else None


def start(wait_seconds=60):
    """Start the server if needed. Returns 'ready' or 'loading' (call again later)."""
    if ready():
        return "ready"
    cfg = _cfg()
    pid_file = _pid_path()
    if not (pid_file.exists() and _ours(int(pid_file.read_text().strip() or 0))):
        for key in ("server", "model", "mmproj"):
            if not config.path(cfg[key]).exists():
                raise VisionError(f"Vision model file missing: {config.path(cfg[key])} (see README, Install).")
        free = _free_vram_gb()
        if free is not None and free < cfg["vram_gb"]:
            raise VisionError(f"Only {free:.0f} GB of GPU memory free; the vision model needs {cfg['vram_gb']} GB.")
        args = [str(config.path(cfg["server"])), "-m", str(config.path(cfg["model"])),
                "--mmproj", str(config.path(cfg["mmproj"])), "--host", "127.0.0.1", "--port", str(cfg["port"]),
                "-c", str(cfg["context"]), "-ngl", "999"]
        flags = 0
        if sys.platform == "win32":  # keeps running if the MCP server stops; no console window
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        log = open(_log_path(), "ab")
        proc = subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags)
        pid_file.write_text(str(proc.pid))
    end = time.time() + wait_seconds
    while time.time() < end:
        if ready():
            return "ready"
        time.sleep(1)
    return "loading"


def _ours(pid):
    """True only for the llama-server we started (same port). Perplexity runs its own llama-server."""
    if not pid:
        return False
    try:
        import psutil
        p = psutil.Process(pid)
        cmd = p.cmdline()
        return "llama-server" in p.name().lower() and str(_cfg()["port"]) in cmd
    except Exception:
        return False


def stop():
    pid_file = _pid_path()
    if not pid_file.exists():
        return "not running"
    pid = int(pid_file.read_text().strip() or 0)
    if _ours(pid):
        import psutil
        psutil.Process(pid).kill()
        pid_file.unlink()
        return "stopped"
    pid_file.unlink()
    return "not running"


def _image_part(path, side=896):
    img = Image.open(path).convert("RGB")
    img.thumbnail((side, side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}


def ask(images, prompt, max_tokens=900, cache=True):
    if start(wait_seconds=0) != "ready":
        raise VisionError("The vision model is still loading. Call again in a minute.")
    body = {"messages": [{"role": "user", "content": [*map(_image_part, images), {"type": "text", "text": prompt}]}],
            "max_tokens": max_tokens, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False},
            "cache_prompt": cache}
    req = urllib.request.Request(_base() + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"].strip()


def fields(text):
    """'KEY: value' lines to a dict with lower-case keys (values may run over several lines)."""
    out, key = {}, None
    for line in text.splitlines():
        head, sep, rest = line.partition(":")
        name = head.strip(" *#-").lower()
        if sep and name and len(name) < 25 and name.replace(" ", "").isalpha():
            key = name
            out[key] = rest.strip(" *")
        elif key and line.strip():
            out[key] += " " + line.strip(" *")
    return out


DRAFTS = """Write three prompts for a text-to-image model that would recreate this exact image.
Each prompt opens with a different reading of the medium; use these guesses as a starting point: {media}.
In every prompt, describe exactly what is there, not what is usual for this kind of picture:
- the subject: who or what, gender and age if a person, hair, face, and what is on the head (bald, hair, hat, hood),
- clothing and objects, with their shapes and colors; when unsure what something is, describe its shape and color,
- where everything is, as "on the left of the picture", "in the center", "at the bottom", and how big,
- the background, the light, the main colors, the texture (lines, grain, brush strokes, flat color).
Never mention things that are not in the image, and never write "no ..." or "without ...".
Write 60 to 120 words per prompt, most important first. Answer with exactly these lines:
DRAFT 1: ...
DRAFT 2: ...
DRAFT 3: ..."""


CHECK = """This image is the REFERENCE. Below is a prompt someone wrote to recreate it with a text-to-image model.
Check the prompt against the image, phrase by phrase. Look at the image itself, not at what is usual for this kind of picture.
List every phrase that is WRONG for this image: wrong size or thickness, wrong count, wrong position, wrong color or brightness,
wrong kind of brush strokes or lines, things the image does not have, and anything the prompt asks to avoid that the image does have.
Then list what the prompt MISSES that matters most for the look.
Answer with exactly these lines:
WRONG: each wrong phrase in quotes, then -> what the image shows instead; separate items with " | " (or "none")
MISSING: up to three things the image shows that the prompt does not say, separated by " | " (or "none")
FIXED PROMPT: the same prompt with every wrong phrase corrected and the missing things added, same length or a little longer. Never write "no ..." or "without ...".

PROMPT: {prompt}"""


def has(path, thing, votes=3, loose=False):
    """True if the image shows `thing`: a yes/no question asked `votes` times, the majority wins (one answer
    alone is sometimes wrong). loose: also counts it when small, hidden, stylized or loosely painted."""
    q = (f"Does this image show any {thing}, even small, partly hidden, stylized or loosely painted? "
         "Answer with one word: yes or no." if loose else
         f"Look only at this image. Is there {'an' if thing[0] in 'aeiou' else 'a'} {thing} in it? "
         "Answer with one word: yes or no.")
    yes = 0
    for i in range(votes):
        yes += ask([path], q, max_tokens=5, cache=False).strip().lower().startswith("yes")
        if yes * 2 > votes or (i + 1 - yes) * 2 > votes:
            break
    return yes * 2 > votes


def check_prompt(reference, prompt):
    """What in a prompt is wrong for the reference, what it misses, and a corrected prompt."""
    f = fields(ask([reference], CHECK.format(prompt=prompt), max_tokens=900))
    return {"wrong": f.get("wrong", ""), "missing": f.get("missing", ""),
            "fixed_prompt": f.get("fixed prompt", "").strip().strip('"')}


def drafts(path, media):
    """Three first-draft prompts, written by the model that sees the image."""
    import re
    text = ask([path], DRAFTS.format(media="; ".join(media)), max_tokens=1200)
    parts = re.split(r"(?im)^\s*\**\s*draft\s*[123]\s*\**\s*:", text)
    return [" ".join(x.split()) for x in parts[1:4] if x.strip()]


def describe(path):
    text = ask([path], DESCRIBE)
    return {"text": text, **fields(text)}


def critique(reference, candidate):
    text = ask([reference, candidate], CRITIQUE, max_tokens=700)
    return {"text": text, **fields(text)}
