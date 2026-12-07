"""How close is a render to the reference? Four measures, each 0-1, and one total 0-100.

- content:     SigLIP 2 image embeddings (what is shown, and the overall style)
- style:       DINOv2 image embeddings (visual structure and texture)
- color:       palette (5 main colors, Lab distance) and tone (lightness histogram)
- composition: structural similarity of small grayscale versions (where things are)
"""
import threading
from functools import lru_cache

import numpy as np
from PIL import Image

from . import config

WEIGHTS = {"content": 0.30, "style": 0.25, "color": 0.30, "composition": 0.15}
# Cosine similarity between two unrelated images is far above 0. These floors map
# "unrelated" to about 0 and "identical" to 1 (measured on test images, see docs).
FLOORS = {"content": 0.40, "style": 0.10}

_lock = threading.Lock()


# ---------- embeddings ----------

@lru_cache(maxsize=1)
def _models():
    import torch
    from transformers import AutoImageProcessor, AutoModel, AutoProcessor

    cfg = config.load()["scoring"]
    cache = str(config.path(cfg["hf_home"]) / "hub")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    def load(cls, name, **kw):
        try:
            return cls.from_pretrained(name, cache_dir=cache, local_files_only=True, **kw)
        except OSError:  # not downloaded yet
            return cls.from_pretrained(name, cache_dir=cache, **kw)

    siglip = load(AutoModel, cfg["siglip"], dtype=dtype).to(device).eval()
    siglip_proc = load(AutoProcessor, cfg["siglip"])
    dino = load(AutoModel, cfg["dino"], dtype=dtype).to(device).eval()
    dino_proc = load(AutoImageProcessor, cfg["dino"])
    return torch, device, dtype, siglip, siglip_proc, dino, dino_proc


@lru_cache(maxsize=256)
def _embed(path, mtime):
    torch, device, dtype, siglip, siglip_proc, dino, dino_proc = _models()
    img = Image.open(path).convert("RGB")
    with torch.inference_mode():
        x = siglip_proc(images=img, return_tensors="pt")["pixel_values"].to(device, dtype)
        s = siglip.get_image_features(pixel_values=x)
        s = getattr(s, "pooler_output", s)
        x = dino_proc(images=img, return_tensors="pt")["pixel_values"].to(device, dtype)
        d = dino(pixel_values=x).last_hidden_state[:, 0]
    s = torch.nn.functional.normalize(s.float(), dim=-1)[0].cpu().numpy()
    d = torch.nn.functional.normalize(d.float(), dim=-1)[0].cpu().numpy()
    return s, d


def _embeddings(path):
    from pathlib import Path
    p = Path(path)
    return _embed(str(p.resolve()), p.stat().st_mtime)


def _rescale(cos, floor):
    return float(np.clip((cos - floor) / (1 - floor), 0, 1))


# ---------- color ----------

def _small(path, side=256):
    img = Image.open(path).convert("RGB")
    img.thumbnail((side, side), Image.LANCZOS)
    return np.asarray(img, dtype=np.float32) / 255.0


def to_lab(rgb):
    """sRGB (0-1, ...x3) to CIE Lab (D65)."""
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def palette(path, k=5, seed=0):
    """The k main colors: list of (hex, share), biggest share first. Also returns their Lab values."""
    rgb = _small(path, 128).reshape(-1, 3)
    lab = to_lab(rgb)
    rng = np.random.default_rng(seed)
    centers = lab[rng.choice(len(lab), k, replace=False)]
    for _ in range(15):
        labels = np.argmin(((lab[:, None] - centers[None]) ** 2).sum(-1), 1)
        for j in range(k):
            if np.any(labels == j):
                centers[j] = lab[labels == j].mean(0)
    shares = np.bincount(labels, minlength=k) / len(labels)
    order = np.argsort(-shares)
    hexes = []
    for j in order:
        mean_rgb = rgb[labels == j].mean(0) if np.any(labels == j) else np.zeros(3)
        hexes.append("#%02x%02x%02x" % tuple(int(round(c * 255)) for c in mean_rgb))
    return [(h, round(float(shares[j]), 3)) for h, j in zip(hexes, order)], centers[order], shares[order]


def _palette_score(a, b):
    """Weighted average Lab distance from each color of `a` to its nearest color in `b`, both ways."""
    _, ca, wa = palette(a)
    _, cb, wb = palette(b)
    d = np.sqrt(((ca[:, None] - cb[None]) ** 2).sum(-1))
    de = 0.5 * ((d.min(1) * wa).sum() + (d.min(0) * wb).sum())
    return float(np.clip(1 - de / 40.0, 0, 1)), float(de)


def _tone_score(a, b):
    la = to_lab(_small(a))[..., 0].ravel()
    lb = to_lab(_small(b))[..., 0].ravel()
    ha, _ = np.histogram(la, 32, (0, 100))
    hb, _ = np.histogram(lb, 32, (0, 100))
    k = np.array([1, 2, 3, 2, 1], float)
    ha = np.convolve(ha.astype(float), k, "same")
    hb = np.convolve(hb.astype(float), k, "same")
    ha, hb = ha / ha.sum(), hb / hb.sum()
    return float(np.minimum(ha, hb).sum()), float(la.mean() - lb.mean()), float(la.std() - lb.std())


# ---------- composition ----------

def _grid(path, n):
    """The image averaged down to n x n cells (layout only, no detail)."""
    return np.asarray(Image.open(path).convert("RGB").resize((n, n), Image.BOX), dtype=np.float32) / 255.0


def _composition(a, b):
    """Where the colors and the light and dark areas sit in the frame.

    Half: average Lab distance between matching cells of an 8 x 8 grid.
    Half: correlation of the 12 x 12 lightness maps (bright and dark areas in the same places).
    """
    de = float(np.sqrt(((to_lab(_grid(a, 8)) - to_lab(_grid(b, 8))) ** 2).sum(-1)).mean())
    la, lb = to_lab(_grid(a, 12))[..., 0].ravel(), to_lab(_grid(b, 12))[..., 0].ravel()
    corr = float(np.corrcoef(la, lb)[0, 1]) if la.std() > 1e-3 and lb.std() > 1e-3 else 0.0
    return 0.5 * float(np.clip(1 - de / 50.0, 0, 1)) + 0.5 * float(np.clip(corr, 0, 1))


# ---------- all together ----------

def compare(reference, candidate):
    """All the measures between two image files. Returns a dict with 'total' (0-100) and the parts."""
    with _lock:
        sr, dr = _embeddings(reference)
        sc, dc = _embeddings(candidate)
    content = _rescale(float(sr @ sc), FLOORS["content"])
    style = _rescale(float(dr @ dc), FLOORS["style"])
    pal, delta_e = _palette_score(reference, candidate)
    tone, d_light, d_contrast = _tone_score(reference, candidate)
    color = 0.6 * pal + 0.4 * tone
    comp = _composition(reference, candidate)
    parts = {"content": content, "style": style, "color": color, "composition": comp}
    total = 100 * sum(WEIGHTS[k] * v for k, v in parts.items())
    return {
        "total": round(total, 1),
        **{k: round(v * 100, 1) for k, v in parts.items()},
        "details": {
            "palette": round(pal * 100, 1), "tone": round(tone * 100, 1),
            "color_distance": round(delta_e, 1),
            # Positive: the reference is lighter / more contrasted than the render.
            "lightness_gap": round(d_light, 1), "contrast_gap": round(d_contrast, 1),
        },
    }
