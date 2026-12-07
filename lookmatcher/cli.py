"""The same tools from a terminal: lookmatcher <command> ..."""
import argparse
import json
import sys

from . import tools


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
    else:
        out = tools.stop_vision()
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
