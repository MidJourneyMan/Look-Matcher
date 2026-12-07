"""Talk to a running ComfyUI: fill a template, queue it, wait, fetch the image."""
import copy
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from functools import lru_cache

from . import config


class ComfyError(RuntimeError):
    pass


def _url():
    return config.load()["comfyui"]["url"].rstrip("/")


def _call(path, data=None, timeout=30):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(_url() + path, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise ComfyError(f"ComfyUI said {e.code}: {e.read().decode(errors='replace')[:1500]}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ComfyError(f"ComfyUI is not reachable at {_url()} ({e}). Start ComfyUI, then try again.") from None


def running():
    try:
        _call("/system_stats", timeout=5)
        return True
    except ComfyError:
        return False


def _home():
    """The ComfyUI folder Look Matcher may start, or None (then the user starts ComfyUI)."""
    path = config.load()["comfyui"].get("path")
    if not path:
        return None
    home = config.path(path)
    return home if (home / "main.py").exists() else None


def _python(home):
    """ComfyUI's own Python: [comfyui] python, else its venv, else the portable build's embedded Python."""
    py = config.load()["comfyui"].get("python")
    if py:
        return config.path(py)
    for exe in (home / "venv/Scripts/python.exe", home / ".venv/Scripts/python.exe",
                home.parent / "python_embeded/python.exe"):
        if exe.exists():
            return exe
    return None


def ensure_running(wait_seconds=180):
    """Start ComfyUI from [comfyui] path when nothing answers at [comfyui] url. Raises ComfyError if it cannot."""
    if running():
        return "running"
    home = _home()
    if home is None:
        raise ComfyError(f"ComfyUI is not reachable at {_url()}. Start ComfyUI, then try again "
                         "(or set [comfyui] path in config.toml so Look Matcher starts it).")
    pid_file = config.runs_dir() / "comfyui.pid"
    started = False
    if pid_file.exists():
        try:
            import psutil
            started = psutil.pid_exists(int(pid_file.read_text().strip() or 0))
        except Exception:
            started = False
    if not started:
        py = _python(home)
        if py is None:
            raise ComfyError(f"No Python found for the ComfyUI in {home} (set [comfyui] python in config.toml).")
        port = urllib.parse.urlparse(_url()).port or 8188
        args = [str(py), "main.py", "--listen", "127.0.0.1", "--port", str(port),
                *config.load()["comfyui"].get("args", [])]
        flags = 0
        if sys.platform == "win32":  # keeps running if the MCP server stops; no console window
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        log = open(config.runs_dir() / "comfyui.log", "ab")
        proc = subprocess.Popen(args, cwd=str(home), stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                creationflags=flags)
        pid_file.write_text(str(proc.pid))
    end = time.time() + wait_seconds
    while time.time() < end:
        if running():
            return "started"
        time.sleep(2)
    raise ComfyError(f"ComfyUI is starting but not ready yet (log: {config.runs_dir() / 'comfyui.log'}). "
                     "Try again in a minute.")


@lru_cache(maxsize=32)
def _choices(node, field):
    info = json.loads(_call(f"/object_info/{node}"))
    spec = info[node]["input"]["required"][field]
    # Older ComfyUI: [[choices...]]; newer: ["COMBO", {"options": [...]}]
    if isinstance(spec[0], list):
        return tuple(spec[0])
    return tuple(spec[1].get("options", []))


def _norm(name):
    return name.replace("\\", "/").lower()


def _resolve(node, field, wanted):
    """Match a file name from the template to ComfyUI's own list (handles / vs \\ and subfolders)."""
    choices = _choices(node, field)
    for c in choices:
        if _norm(c) == _norm(wanted):
            return c
    base = _norm(wanted).rsplit("/", 1)[-1]
    for c in choices:
        if _norm(c).rsplit("/", 1)[-1] == base:
            return c
    raise ComfyError(f"ComfyUI has no {field} called '{wanted}'. Put the file in ComfyUI's models folder (see README).")


def loras(folder):
    """LoRA files ComfyUI offers in one subfolder of its loras folder."""
    prefix = _norm(folder).strip("/") + "/"
    return [c.replace("\\", "/") for c in _choices("LoraLoaderModelOnly", "lora_name") if _norm(c).startswith(prefix)]


def load_template(model):
    entry = config.models()[model]
    return json.loads(config.path(entry["template"]).read_text(encoding="utf-8"))


def build_graph(model, settings, lora_list=()):
    """The ComfyUI graph for one render. settings: prompt, seed, width, height, steps, cfg, sampler, scheduler."""
    ensure_running()
    tpl = load_template(model)
    graph = copy.deepcopy(tpl["graph"])
    loaders = {"UNETLoader": ("unet_name", "diffusion_model"), "CLIPLoader": ("clip_name", "text_encoder"),
               "VAELoader": ("vae_name", "vae"), "CheckpointLoaderSimple": ("ckpt_name", "checkpoint")}
    for node in graph.values():
        if node["class_type"] in loaders:
            field, key = loaders[node["class_type"]]
            node["inputs"][field] = _resolve(node["class_type"], field, tpl["files"][key])
    values = {**tpl["defaults"], **{k: v for k, v in settings.items() if v is not None}}
    for key, (node_id, field) in tpl["params"].items():
        if key in values:
            graph[node_id]["inputs"][field] = values[key]
    # LoRAs: a chain of LoraLoaderModelOnly between the model loader and the sampler.
    source = list(tpl["lora_chain"]["model_from"])
    for i, lora in enumerate(lora_list):
        node_id = f"lora{i}"
        graph[node_id] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": source, "lora_name": _resolve("LoraLoaderModelOnly", "lora_name", lora["name"]),
            "strength_model": float(lora.get("strength", 1.0))}}
        source = [node_id, 0]
    to_node, to_field = tpl["lora_chain"]["model_to"]
    graph[to_node]["inputs"][to_field] = source
    return graph, values


def submit(graph):
    ensure_running()
    out = json.loads(_call("/prompt", {"prompt": graph, "client_id": str(uuid.uuid4())}))
    if out.get("node_errors"):
        raise ComfyError(f"ComfyUI refused the workflow: {json.dumps(out['node_errors'])[:1500]}")
    return out["prompt_id"]


def status(prompt_id):
    """'done' with the image info, 'error' with the message, or 'waiting'."""
    hist = json.loads(_call(f"/history/{prompt_id}"))
    if prompt_id not in hist:
        return {"state": "waiting"}
    entry = hist[prompt_id]
    st = entry.get("status", {})
    if st.get("status_str") == "error":
        msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
        detail = msgs[0][1].get("exception_message", "") if msgs else json.dumps(st)[:800]
        return {"state": "error", "message": detail.strip()}
    if st.get("completed"):
        for node_out in entry.get("outputs", {}).values():
            if node_out.get("images"):
                return {"state": "done", "image": node_out["images"][0]}
        return {"state": "error", "message": "finished without an image"}
    return {"state": "waiting"}


def fetch(image):
    q = urllib.parse.urlencode({"filename": image["filename"], "subfolder": image.get("subfolder", ""),
                                "type": image.get("type", "temp")})
    return _call(f"/view?{q}", timeout=60)


def wait(prompt_id, seconds):
    """Wait up to `seconds`. Returns the status dict (state stays 'waiting' if it is not done yet)."""
    end = time.time() + seconds
    while True:
        st = status(prompt_id)
        if st["state"] != "waiting" or time.time() >= end:
            return st
        time.sleep(0.3)
