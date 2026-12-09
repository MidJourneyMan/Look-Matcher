"""How close is a render to the reference? Four measures, each 0-1, and one total 0-100.

- content:     SigLIP 2 image embeddings (what is shown, and the overall style)
- style:       DINOv2 image embeddings (visual structure and texture), and the medium: SigLIP 2 rates
               each image against a list of media (photo, oil painting, ink comic, pixel art...) and the
               two ratings are compared, so a painting cannot pass for an ink drawing
- color:       palette (overlap of the full color histograms) and tone (lightness histogram), each read twice:
               every pixel counted, and with big flat areas capped; the lower reading counts, so a plain
               background that matches cannot hide a subject whose colors are wrong
- composition: DINOv2 features of each cell of a 4 x 4 grid (what is where in the frame)
"""
import threading
from functools import lru_cache

import numpy as np
from PIL import Image

from . import config

WEIGHTS = {"content": 0.30, "style": 0.25, "color": 0.30, "composition": 0.15}
# Cosine similarity between two unrelated images is far above 0. These floors map
# "unrelated" to about 0 and "identical" to 1 (measured on test images, see docs).
FLOORS = {"content": 0.40, "style": 0.10, "composition": 0.20, "palette": 0.15}

# What SigLIP 2 rates each image against. Written as media only (no genres like "concept art",
# which swallow everything). Each one doubles as prompt words for the agent.
MEDIA = ["a photograph", "a film photograph with grain", "a casual phone snapshot", "a 3D render",
         "a digital painting", "an oil painting", "a watercolor painting", "a gouache or acrylic painting",
         "a comic book illustration with black ink outlines and flat colors", "an anime illustration",
         "a flat vector illustration", "pixel art", "a pencil or charcoal drawing", "an etching or engraving",
         "a woodblock print", "a screen-printed poster", "a vintage travel poster", "neon line art on black",
         "an abstract generative artwork", "a collage", "a low poly render", "a claymation figure"]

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
    s = torch.nn.functional.normalize(s.float(), dim=-1)[0].cpu().numpy()
    d, g = _dino(img)
    return s, d, g


def _dino(img):
    """DINOv2 on the whole frame squeezed to 224 x 224 (its usual center crop would drop the top and
    bottom of tall images). The CLS token gives the style; the patches, pooled to 4 x 4, the layout."""
    torch, device, dtype, _, _, dino, dino_proc = _models()
    sq = np.asarray(img.resize((224, 224), Image.BICUBIC), np.float32) / 255.0
    mean, std = np.array(dino_proc.image_mean, np.float32), np.array(dino_proc.image_std, np.float32)
    with torch.inference_mode():
        x = torch.tensor((sq - mean) / std).permute(2, 0, 1)[None].to(device, dtype)
        out = dino(pixel_values=x).last_hidden_state
        d = out[:, 0]
        h = out[0, 1:].float()
        side = int(round(h.shape[0] ** 0.5))
        g = h.reshape(side, side, -1).permute(2, 0, 1)[None]
        g = torch.nn.functional.adaptive_avg_pool2d(g, 4)[0].permute(1, 2, 0).reshape(16, -1)
    d = torch.nn.functional.normalize(d.float(), dim=-1)[0].cpu().numpy()
    g = torch.nn.functional.normalize(g, dim=-1).cpu().numpy()
    return d, g


@lru_cache(maxsize=256)
def _mirrored_grid(path, mtime):
    """The layout grid of the image flipped left to right."""
    from PIL import ImageOps
    return _dino(ImageOps.mirror(Image.open(path).convert("RGB")))[1]


@lru_cache(maxsize=1)
def _media_text():
    """SigLIP 2 text features of MEDIA, and the model's logit scale."""
    torch, device, dtype, siglip, siglip_proc, _, _ = _models()
    with torch.inference_mode():
        t = siglip_proc(text=MEDIA, padding="max_length", max_length=64, return_tensors="pt").to(device)
        f = siglip.get_text_features(**t)
        f = getattr(f, "pooler_output", f)
        scale = float(siglip.logit_scale.exp())
    return torch.nn.functional.normalize(f.float(), dim=-1).cpu().numpy(), scale


def _medium(s):
    """How much an image (its SigLIP 2 features) reads as each medium in MEDIA; sums to 1."""
    tf, scale = _media_text()
    z = (tf @ s) * scale
    z = np.exp(z - z.max())
    return z / z.sum()


def medium_guess(path, top=3):
    """The media an image most reads as: [(medium, percent), ...]."""
    with _lock:
        s, _, _ = _embeddings(path)
        m = _medium(s)
    return [(MEDIA[i], round(float(m[i]) * 100)) for i in np.argsort(-m)[:top]]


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


def _smooth(h, sigma=1.0):
    """Gaussian blur along every axis of a histogram, so near colors count as near."""
    r = int(3 * sigma + 0.5)
    x = np.arange(-r, r + 1)
    k = np.exp(-x ** 2 / (2 * sigma ** 2))
    k /= k.sum()
    for ax in range(h.ndim):
        h = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), ax, h)
    return h


# In the second reading of the color part, no single color (one histogram bin) counts for more than this share
# of the picture. Found on a 3D render that is 90% black: a render with the same black background and an object
# three times too bright still got 77 for color, because every pixel counted the same. Measured on 400 pairs of
# the same prompt with another seed and 210 unrelated pairs: the two groups stay as far apart as before.
FLAT_CAP = {"palette": 0.05, "tone": 0.10}


def _capped(h, cap):
    """A histogram of shares in which no bin counts for more than `cap`."""
    h = np.minimum(h / h.sum(), cap)
    return h / h.sum()


@lru_cache(maxsize=256)
def _color_hist(path, mtime):
    """The Lab color histogram of an image, blurred a little, read two ways: every pixel counted, and with big
    flat areas capped (FLAT_CAP)."""
    lab = to_lab(_small(path, 128)).reshape(-1, 3)
    h, _ = np.histogramdd(lab, bins=(10, 16, 16), range=((0, 100), (-80, 80), (-80, 80)))
    out = []
    for x in (h / h.sum(), _capped(h, FLAT_CAP["palette"])):
        x = _smooth(x)
        out.append(x / x.sum())
    return tuple(out)


def _palette_score(a, b):
    """How much of the two images' colors overlap: a full Lab color histogram, blurred a little.
    (A few main colors are not enough: they average a teal-to-ochre sky into one khaki.)
    The lower of two readings: every pixel counted, and big flat areas capped (see FLAT_CAP).
    Also returns the weighted Lab distance between the 5 main colors, for the agent."""
    from pathlib import Path
    ha, hb = (_color_hist(str(Path(x).resolve()), Path(x).stat().st_mtime) for x in (a, b))
    overlap = min(float(np.minimum(x, y).sum()) for x, y in zip(ha, hb))
    _, ca, wa = palette(a)
    _, cb, wb = palette(b)
    d = np.sqrt(((ca[:, None] - cb[None]) ** 2).sum(-1))
    de = 0.5 * ((d.min(1) * wa).sum() + (d.min(0) * wb).sum())
    return _rescale(overlap, FLOORS["palette"]), float(de)


def _tone_score(a, b):
    """Overlap of the two lightness histograms: the lower of two readings, every pixel counted and big flat areas
    capped (see FLAT_CAP). Also returns the gaps in average lightness and in contrast, reference minus render."""
    la = to_lab(_small(a))[..., 0].ravel()
    lb = to_lab(_small(b))[..., 0].ravel()
    ha, _ = np.histogram(la, 32, (0, 100))
    hb, _ = np.histogram(lb, 32, (0, 100))
    k = np.array([1, 2, 3, 2, 1], float)

    def overlap(x, y):
        x, y = np.convolve(x, k, "same"), np.convolve(y, k, "same")
        return float(np.minimum(x / x.sum(), y / y.sum()).sum())
    ha, hb = ha.astype(float), hb.astype(float)
    tone = min(overlap(ha, hb), overlap(_capped(ha, FLAT_CAP["tone"]), _capped(hb, FLAT_CAP["tone"])))
    return tone, float(la.mean() - lb.mean()), float(la.std() - lb.std())



CELLS = [["top-left", "top", "top-right"], ["left", "center", "right"], ["bottom-left", "bottom", "bottom-right"]]


def _hue_name(a, b):
    """A rough color name for a Lab (a, b) pair."""
    if np.hypot(a, b) < 10:
        return "gray"
    h = (np.degrees(np.arctan2(b, a)) + 360) % 360
    for limit, name in ((20, "pink"), (50, "red"), (75, "orange"), (100, "yellow"), (160, "green"),
                        (230, "cyan"), (290, "blue"), (330, "purple"), (360, "pink")):
        if h < limit:
            return name
    return "pink"


def layout_hints(reference, candidate, top=3):
    """Plain-words differences between a 3 x 3 grid of the two images, biggest first.

    For example "top-left: the reference is much darker". Lets the agent fix framing and placement,
    which the composition score measures but does not explain.
    """
    ra, ca = to_lab(_grid(reference, 3)), to_lab(_grid(candidate, 3))
    out = []
    for i in range(3):
        for j in range(3):
            r, c = ra[i, j], ca[i, j]
            de = float(np.sqrt(((r - c) ** 2).sum()))
            if de < 12:
                continue
            words = []
            dl = r[0] - c[0]
            if abs(dl) >= 8:
                words.append(("much " if abs(dl) >= 20 else "") + ("lighter" if dl > 0 else "darker"))
            cr, cc = np.hypot(r[1], r[2]), np.hypot(c[1], c[2])
            if abs(cr - cc) >= 8:
                words.append("more colorful" if cr > cc else "less colorful (grayer)")
            hr, hc = _hue_name(r[1], r[2]), _hue_name(c[1], c[2])
            if hr != hc and max(cr, cc) >= 10:
                words.append(f"{hr} where the render is {hc}")
            if words:
                out.append((de, f"{CELLS[i][j]}: the reference is " + ", ".join(words)))
    return [t for _, t in sorted(out, reverse=True)[:top]]

# ---------- composition ----------

def _grid(path, n):
    """The image averaged down to n x n cells (layout only, no detail)."""
    return np.asarray(Image.open(path).convert("RGB").resize((n, n), Image.BOX), dtype=np.float32) / 255.0


def _composition(ga, gb):
    """What is where: average similarity of the DINOv2 features of matching cells of a 4 x 4 grid.

    It sees shapes and objects, not exact colors: a brighter green skull in the right place still counts
    as the right layout (an older pixel-color version scored such renders near 0). Measured on 82 test images
    it separates "same layout" from "unrelated" about twice as well as that older version.
    """
    return _rescale(float((ga * gb).sum(-1).mean()), FLOORS["composition"])


# ---------- all together ----------

# What a total means, measured on 82 test images (Dec 2026): two renders of the same prompt with
# only the seed changed score about 93 (90% of them above 88); two unrelated images score about 15
# (90% below 27); the seed alone moves a score by about 2 points.
VERDICTS = ((90, "as close as a re-render of the same prompt"), (85, "very close"),
            (75, "close, with small visible differences"), (65, "same idea, clear differences"),
            (45, "partly similar"), (0, "different"))


def verdict(total):
    """The total in plain words."""
    return next(text for limit, text in VERDICTS if total >= limit)


def compare(reference, candidate):
    """All the measures between two image files. Returns a dict with 'total' (0-100) and the parts."""
    with _lock:
        sr, dr, gr = _embeddings(reference)
        sc, dc, gc = _embeddings(candidate)
        mr, mc = _medium(sr), _medium(sc)
    content = _rescale(float(sr @ sc), FLOORS["content"])
    # Mostly look-alike texture (DINOv2), plus the same medium (overlap of the two medium ratings).
    # The medium rating can misread one image, so it only nudges the score; its main use is the
    # medium_reference / medium_render feedback to the agent.
    medium = float(np.minimum(mr, mc).sum())
    style = 0.65 * _rescale(float(dr @ dc), FLOORS["style"]) + 0.35 * medium
    pal, delta_e = _palette_score(reference, candidate)
    tone, d_light, d_contrast = _tone_score(reference, candidate)
    color = 0.6 * pal + 0.4 * tone
    comp = _composition(gr, gc)
    from pathlib import Path
    pc = Path(candidate)
    with _lock:
        gm = _mirrored_grid(str(pc.resolve()), pc.stat().st_mtime)
    # Positive: the render, flipped left to right, has the reference's layout better (left and right swapped).
    mirror_gain = _composition(gr, gm) - comp
    parts = {"content": content, "style": style, "color": color, "composition": comp}
    total = 100 * sum(WEIGHTS[k] * v for k, v in parts.items())
    return {
        "total": round(total, 1),
        "verdict": verdict(total),
        **{k: round(v * 100, 1) for k, v in parts.items()},
        "details": {
            "palette": round(pal * 100, 1), "tone": round(tone * 100, 1),
            "color_distance": round(delta_e, 1),
            # Positive: the reference is lighter / more contrasted than the render.
            "lightness_gap": round(d_light, 1), "contrast_gap": round(d_contrast, 1),
            "medium_match": round(medium * 100, 1),
            "mirror_gain": round(mirror_gain * 100, 1),
            "medium_reference": [(MEDIA[i], round(float(mr[i]) * 100)) for i in np.argsort(-mr)[:3]],
            "medium_render": [(MEDIA[i], round(float(mc[i]) * 100)) for i in np.argsort(-mc)[:3]],
        },
        "layout_hints": layout_hints(reference, candidate),
    }
