"""Everything Look Matcher needs besides Python itself, installed inside its own folder.

`lookmatcher install` (run by install.bat) does each step only when it is missing, so it is safe
to run again after a failed download:
  1. llama.cpp (Windows CUDA build)             -> vendor/llama.cpp
  2. the vision model, Qwen4 35B-A3B (GGUF)     -> models/qwen4
  3. ComfyUI with its own Python environment    -> vendor/ComfyUI
  4. the image models (Krea 2 Turbo by default) -> ComfyUI's models folder
  5. the scoring models, SigLIP 2 and DINOv2    -> models/hf
Paths come from config.toml / config.local.toml, so an existing ComfyUI or model files are reused.
Versions are pinned to the ones Look Matcher was tested with.
"""
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from . import config

LLAMA_BUILD = "b13002"
LLAMA_ZIPS = (f"llama-{LLAMA_BUILD}-bin-win-cuda-13.5-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip")
LLAMA_URL = "https://github.com/ggml-org/llama.cpp/releases/download/{build}/{name}"

QWEN_REPO = "ggml-org/Qwen4-35B-A3B-GGUF"
QWEN_FILES = ("Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf", "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf",
              "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf", "mmproj-Qwen4-35B-A3B-Q8_0.gguf")

COMFY_REPO = "https://github.com/Comfy-Org/ComfyUI"
COMFY_COMMIT = "43fe2cb065644a654adbefc5d06f60b0cf098b73"  # ComfyUI 0.47.0 (+46): needed by the newer image models
TORCH_INDEX = "https://download.pytorch.org/whl/cu130"
COMFY_TORCH = ("torch==2.10.0", "torchvision==0.25.0", "torchaudio==2.10.0")

# The image models: (Hugging Face repo, file in the repo, ComfyUI models subfolder), and the download size.
# Files are found by name anywhere in ComfyUI's models folder, so files already there are never fetched again.
IMAGE_MODELS = {
    "krea2_turbo": (19, [
        ("Comfy-Org/Krea-2", "diffusion_models/krea2_turbo_fp8_scaled.safetensors", "diffusion_models"),
        ("Comfy-Org/Krea-2", "text_encoders/qwen3vl_4b_fp8_scaled.safetensors", "text_encoders"),
        ("Comfy-Org/Krea-2", "vae/qwen_image_vae.safetensors", "vae")]),
    "minimax_h3_image": (41, [
        ("Comfy-Org/MiniMax-H3-Image", "diffusion_models/minimax_h3_image_pruned_w4a8.safetensors", "diffusion_models"),
        ("Comfy-Org/MiniMax-H3-Image", "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors", "text_encoders"),
        ("Comfy-Org/MiniMax-H3-Image", "vae/minimax_h3_image_vae_fp16.safetensors", "vae")]),
    "ideogram4": (31, [
        ("Comfy-Org/Ideogram-4", "diffusion_models/ideogram4_int8_convrot.safetensors", "diffusion_models"),
        ("Comfy-Org/Ideogram-4", "diffusion_models/ideogram4_unconditional_int8_convrot.safetensors", "diffusion_models"),
        ("Comfy-Org/Ideogram-4", "text_encoders/qwen3vl_8b_fp8_scaled.safetensors", "text_encoders"),
        ("Comfy-Org/Ideogram-4", "vae/flux2-vae.safetensors", "vae")]),
    "flux3_klein": (11, [  # gated: accept the license on Hugging Face and log in first (README)
        ("black-forest-labs/flux-3-image-klein-comfy", "diffusion_models/flux3-image-klein-int8-convrot.safetensors", "diffusion_models"),
        ("black-forest-labs/flux-3-image-klein-comfy", "text_encoders/qwen3vl_4b_int8_convrot.safetensors", "text_encoders"),
        ("Comfy-Org/Ideogram-4", "vae/flux2-vae.safetensors", "vae")]),
    "moss_image": (13, [
        ("Comfy-Org/MOSS-Image", "diffusion_models/moss_image_sft_int8_convrot.safetensors", "diffusion_models"),
        ("Comfy-Org/MOSS-Image", "text_encoders/qwen3.5_9b_w4a8_gptq.safetensors", "text_encoders"),
        ("Comfy-Org/MOSS-Image", "vae/flux2-vae_small.safetensors", "vae")]),
    "anima": (5, [
        ("circlestone-labs/Anima", "split_files/diffusion_models/anima-base-v1.0.safetensors", "diffusion_models"),
        ("circlestone-labs/Anima", "split_files/text_encoders/qwen_3_06b_base.safetensors", "text_encoders"),
        ("circlestone-labs/Anima", "split_files/vae/qwen_image_vae.safetensors", "vae")]),
}
DEFAULT_MODELS = ("krea2_turbo",)

created = []  # every folder or file this run made, reported at the end


def say(text):
    print(text, flush=True)


def run(args, **kw):
    say("  > " + " ".join(str(a) for a in args))
    subprocess.run([str(a) for a in args], check=True, **kw)


def download(url, dest):
    """Plain HTTP download with a progress line, to a .part file first."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url) as r, open(part, "wb") as f:
        total, done, shown = int(r.headers.get("Content-Length", 0)), 0, -1
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            pct = done * 100 // total if total else 0
            if pct // 10 != shown:
                shown = pct // 10
                say(f"    {done >> 20} MB" + (f" of {total >> 20} MB" if total else ""))
    part.replace(dest)


def hf_file(repo, name, local_dir):
    from huggingface_hub import hf_hub_download
    say(f"  downloading {name} from huggingface.co/{repo}")
    return Path(hf_hub_download(repo, name, local_dir=str(local_dir)))


# ---------- steps ----------

def llama():
    server = config.path(config.load()["vision"]["server"])
    if server.exists():
        say(f"1. llama.cpp: already there ({server})")
        return
    say(f"1. llama.cpp {LLAMA_BUILD} -> {server.parent}")
    tmp = config.PROJECT_DIR / "vendor" / "_downloads"
    for name in LLAMA_ZIPS:
        z = tmp / name
        if not z.exists():
            download(LLAMA_URL.format(build=LLAMA_BUILD, name=name), z)
        with zipfile.ZipFile(z) as f:
            f.extractall(server.parent)
    shutil.rmtree(tmp)
    if not server.exists():
        sys.exit(f"llama-server.exe was not in the download. Look in {server.parent}.")
    created.append(server.parent)


def vision_model():
    cfg = config.load()["vision"]
    folder = config.path(cfg["model"]).parent
    missing = [n for n in QWEN_FILES if not (folder / n).exists()]
    if not missing:
        say(f"2. Vision model: already there ({folder})")
        return
    say(f"2. Vision model, Qwen4 35B-A3B (about 32 GB) -> {folder}")
    for n in missing:
        hf_file(QWEN_REPO, n, folder)
        created.append(folder / n)


def comfyui():
    cfg = config.load()["comfyui"]
    if not cfg.get("path"):
        say("3. ComfyUI: [comfyui] path is empty, so you start your own ComfyUI. Skipped.")
        return None
    home = config.path(cfg["path"])
    if (home / "main.py").exists():
        say(f"3. ComfyUI: already there ({home})")
        return home
    say(f"3. ComfyUI (pinned version) with its own Python -> {home}")
    if not shutil.which("git"):
        sys.exit("git is needed to get ComfyUI. Install Git for Windows, then run install.bat again.")
    if home.exists() and any(home.iterdir()):
        sys.exit(f"{home} exists but has no main.py. Move it away, then run install.bat again.")
    run(["git", "clone", COMFY_REPO, home])
    run(["git", "-C", home, "checkout", "--quiet", COMFY_COMMIT])
    created.append(home)
    # ComfyUI gets its own environment, so its packages never clash with Look Matcher's.
    base = getattr(sys, "_base_executable", sys.executable)
    run([base, "-m", "venv", home / "venv"])
    py = home / "venv" / "Scripts" / "python.exe"
    run([py, "-m", "pip", "install", "--upgrade", "pip"])
    run([py, "-m", "pip", "install", *COMFY_TORCH, "--index-url", TORCH_INDEX])
    run([py, "-m", "pip", "install", "-r", home / "requirements.txt"])
    return home


def image_models(home, names):
    if home is None:
        say("4. Image models: put their files in your ComfyUI's models folder yourself (see README). Skipped.")
        return
    models = home / "models"
    have = {p.name for p in models.rglob("*.safetensors")} if models.exists() else set()
    stage = config.PROJECT_DIR / "models" / "_download"
    for name in names:
        size, files = IMAGE_MODELS[name]
        missing = [(r, f, d) for r, f, d in files if f.rsplit("/", 1)[-1] not in have]
        if not missing:
            say(f"4. {name}: already in {models}")
            continue
        say(f"4. {name} (about {size} GB) -> {models}")
        for repo, f, sub in missing:
            try:
                got = hf_file(repo, f, stage)
            except Exception as e:
                if "Gated" in type(e).__name__ or "401" in str(e) or "403" in str(e):
                    say(f"   {repo} is gated: accept its license on huggingface.co/{repo}, run  .venv\\Scripts\\hf auth login ,"
                        " then run install.bat again. Skipped.")
                    break
                raise
            target = models / sub / got.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(got), str(target))
            have.add(target.name)
            created.append(target)


def scoring_models():
    folder = config.path(config.load()["scoring"]["hf_home"])
    say(f"5. Scoring models, SigLIP 2 and DINOv2 (about 5 GB) -> {folder}")
    before = folder.exists()
    from . import scoring
    scoring._models()  # downloads them on first use
    if not before:
        created.append(folder)


def main(skip_comfyui=False, skip_vision=False, models=None):
    names = list(IMAGE_MODELS) if models in (["all"], "all") else (models or list(DEFAULT_MODELS))
    unknown = [n for n in names if n not in IMAGE_MODELS]
    if unknown:
        sys.exit(f"Unknown model(s): {', '.join(unknown)}. Choose from: {', '.join(IMAGE_MODELS)}, or all.")
    say(f"Installing into {config.PROJECT_DIR}\n")
    if not skip_vision:
        llama()
        vision_model()
    home = None if skip_comfyui else comfyui()
    if not skip_comfyui:
        image_models(home, names)
    scoring_models()
    say("\nDone.")
    if created:
        say("Created:")
        for p in created:
            say(f"  {p}")
    else:
        say("Nothing new was needed.")
    say("\nNext: make the skill file with  .venv\\Scripts\\lookmatcher skill  and connect Perplexity (README).")
    return {"created": [str(p) for p in created]}
