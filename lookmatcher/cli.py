"""The same tools from a terminal: lookmatcher <command> ..."""
import argparse
import json
import sys

from . import tools


def make_skill_zip():
    """dist/look-matcher-skill.zip holding look-matcher/SKILL.md, the layout Perplexity expects."""
    import zipfile
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    out = root / "dist" / "look-matcher-skill.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(root / "skill" / "SKILL.md", "look-matcher/SKILL.md")
    return str(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="lookmatcher", description="Look Matcher tools from the command line.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", help="start a run for one image")
    s.add_argument("image")
    s.add_argument("--note", default=None)
    s = sub.add_parser("analyze", help="describe the reference")
    s.add_argument("--run", default="latest")
    sub.add_parser("models", help="list image models and LoRAs")
    s = sub.add_parser("attempt", help="render, score and critique one prompt")
    s.add_argument("prompt")
    s.add_argument("--run", default="latest")
    s.add_argument("--model", default="krea2_turbo")
    s.add_argument("--reasoning", default="")
    s.add_argument("--seed", type=int)
    s.add_argument("--cfg", type=float)
    s.add_argument("--steps", type=int)
    s = sub.add_parser("check", help="result of an attempt still rendering")
    s.add_argument("--run", default="latest")
    s.add_argument("--n", type=int)
    for name in ("status", "history"):
        s = sub.add_parser(name)
        s.add_argument("--run", default="latest")
    s = sub.add_parser("finish", help="export the best attempt")
    s.add_argument("summary")
    s.add_argument("--run", default="latest")
    s = sub.add_parser("report", help="write the HTML report")
    s.add_argument("--run", default="latest")
    sub.add_parser("stop-vision", help="stop the vision model")
    s = sub.add_parser("index", help="one page for all runs of the images in a folder")
    s.add_argument("folder")
    sub.add_parser("skill", help="make dist/look-matcher-skill.zip to upload in Perplexity")
    s = sub.add_parser("install", help="get llama.cpp, the vision model, ComfyUI and the image and scoring models")
    s.add_argument("--skip-comfyui", action="store_true", help="you run your own ComfyUI with the Krea files in it")
    s.add_argument("--skip-vision", action="store_true", help="llama.cpp and the vision model are already set up")
    s.add_argument("--models", nargs="+", metavar="MODEL", help="image models to get: krea2_turbo (default), "
                   "minimax_h3_image, ideogram4, flux3_klein, moss_image, anima, or all")
    a = p.parse_args(argv)

    if a.cmd == "start":
        out = tools.start_match(a.image, a.note)
    elif a.cmd == "analyze":
        out = tools.analyze_reference(a.run)
    elif a.cmd == "models":
        out = tools.list_models()
    elif a.cmd == "attempt":
        out = tools.attempt(a.run, a.model, a.prompt, a.reasoning, seed=a.seed, cfg=a.cfg, steps=a.steps)
    elif a.cmd == "check":
        out = tools.check_attempt(a.run, a.n)
    elif a.cmd == "status":
        out = tools.status(a.run)
    elif a.cmd == "history":
        out = tools.history(a.run)
    elif a.cmd == "finish":
        out = tools.finish(a.run, a.summary)
    elif a.cmd == "report":
        out = tools.build_report(a.run)
    elif a.cmd == "skill":
        out = {"skill_zip": make_skill_zip()}
    elif a.cmd == "install":
        from . import install
        install.main(a.skip_comfyui, a.skip_vision, a.models)
        return
    elif a.cmd == "index":
        from . import batch
        out = {"index": batch.build_index(a.folder)}
    else:
        out = tools.stop_vision()
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
