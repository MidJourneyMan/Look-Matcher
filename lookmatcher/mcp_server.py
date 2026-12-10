"""MCP server: the Look Matcher tools for Perplexity Portable Computer (stdio)."""
import inspect
import json
import time
import traceback

import anyio
from mcp.server.mcpserver import MCPServer

from . import comfy, config, runs, tools, vision

server = MCPServer(
    name="look-matcher",
    instructions=(
        "Look Matcher: recreate the look of a reference image with local image models. "
        "Follow the look-matcher skill. Start with start_match, then try_drafts (the vision model's first "
        "drafts), then your own drafts with try_variants, then attempt once per round (or try_seeds / "
        "try_variants to test several renders in one round), then finish. Every run starts fresh: do not start "
        "from a prompt remembered from an earlier session on the same image. Each tool answers within about "
        "90 seconds."
    ),
)

KNOWN = (runs.RunError, comfy.ComfyError, vision.VisionError)


def _log(fn, args, kwargs, seconds, result):
    """One line per tool call in runs/calls.jsonl: what the agent asked for and how long it took."""
    try:
        short = lambda v: v[:300] if isinstance(v, str) else [short(x) for x in v[:8]] if isinstance(v, list) else v
        given = inspect.signature(fn).bind(*args, **kwargs).arguments
        line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": fn.__name__, "seconds": round(seconds, 1),
                "args": {k: short(v) for k, v in given.items() if v is not None}}
        if isinstance(result, dict) and result.get("error"):
            line["error"] = str(result["error"])[:300]
        with open(config.runs_dir() / "calls.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    except Exception:  # the log must never break a tool
        pass


async def _run(fn, *args, **kwargs):
    def call():
        t0 = time.time()
        try:
            out = fn(*args, **kwargs)
        except KNOWN as e:
            out = {"error": str(e)}
        except Exception as e:  # report, don't crash the server
            out = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        _log(fn, args, kwargs, time.time() - t0, out)
        return out
    return json.dumps(await anyio.to_thread.run_sync(call), indent=1, ensure_ascii=False)


@server.tool()
async def start_match(image: str, note: str = "") -> str:
    """Start matching one reference image (full file path). Returns the run_id, render size, main colors,
    the vision model's description of the look (subject, medium, light, camera, palette, texture) and
    `first_drafts`: four prompts it wrote while looking at the image; try_drafts renders them (see `next_step`).
    `note` is optional: anything the user said about the image."""
    return await _run(tools.start_match, image, note or None)


@server.tool()
async def analyze_reference(run_id: str = "latest") -> str:
    """The vision model's description of the reference and, before the first attempt, the first drafts to render.
    Call again if start_match said the model was loading."""
    return await _run(tools.analyze_reference, run_id)


@server.tool()
async def list_models() -> str:
    """The image models you can use, with their prompt style, default settings and available LoRAs."""
    return await _run(tools.list_models)


@server.tool()
async def attempt(run_id: str, model: str, prompt: str, reasoning: str, seed: int | None = None,
                  cfg: float | None = None, steps: int | None = None, sampler: str | None = None,
                  scheduler: str | None = None, width: int | None = None, height: int | None = None,
                  loras: list[dict] | None = None) -> str:
    """One round: render `prompt` on `model`, score it against the reference (total 0-100 and parts:
    content, style, color, composition) and get the vision model's critique of the differences.
    `reasoning`: what you changed since the best attempt and why (one or two sentences).
    Leave settings empty to keep the model's defaults and the run's seed and size.
    `loras`: optional list like [{"name": "Krea/x.safetensors", "strength": 0.8}].
    Returns the image path: you can open it and the reference to look yourself."""
    return await _run(tools.attempt, run_id, model, prompt, reasoning, seed=seed, width=width, height=height,
                      steps=steps, cfg=cfg, sampler=sampler, scheduler=scheduler, loras=loras)


@server.tool()
async def try_drafts(run_id: str, reasoning: str, model: str | None = None) -> str:
    """Render the prompts the vision model wrote, exactly as written, in one call, counted as one round: the
    `first_drafts` at the start of a run, or the `fresh_look.prompts` a stuck run gets. Nothing to copy.
    `model`: optional. Left empty, the first drafts go to the fastest model and a fresh look to the model that
    is ahead on average. Returns every render's score and the full result of the best one."""
    return await _run(tools.try_drafts, run_id, reasoning, model)


@server.tool()
async def try_seeds(run_id: str, count: int = 4, n: int | None = None) -> str:
    """Render the best attempt (or attempt n) again with `count` new seeds (2-6) in one call, counted as one round.
    The seed decides much of the layout: use this when composition is low. If a new seed wins, it becomes
    the run's seed. Returns every seed's score and the full result of the best one."""
    return await _run(tools.try_seeds, run_id, count, n)


@server.tool()
async def try_variants(run_id: str, prompts: list[str], reasoning: str, model: str | None = None,
                       seed: int | None = None, cfg: float | None = None, steps: int | None = None,
                       loras: list[dict] | None = None, models: list[str] | None = None) -> str:
    """Render 2-4 prompts in one call, counted as one round: 2-4 clearly different prompts on one model, or with
    `models`, one model per prompt (one prompt and 2-4 models tries the same prompt on each model, each with its
    own default settings). Returns every render's score and the full result of the best one. With `models`,
    `result` says which model is ahead on average over its seeds: continue on that one.
    `model`: optional. Left empty: the model whose best prompt scores best on average so far.
    A render already made in this run is never made twice: it gets a new seed (for more seeds, use try_seeds).
    For the vision model's own prompts (`first_drafts`, `fresh_look.prompts`) use try_drafts instead."""
    return await _run(tools.try_variants, run_id, prompts, reasoning, model, seed, cfg, steps, loras, models)


@server.tool()
async def check_attempt(run_id: str = "latest", n: int | None = None) -> str:
    """Result of an attempt that was still rendering (the last one if n is not given)."""
    return await _run(tools.check_attempt, run_id, n)


@server.tool()
async def status(run_id: str = "latest") -> str:
    """Where a run stands: rounds done and left, best score, plateau, whether a stop rule is met, best prompt,
    and the prompts of a fresh look that has not been tried yet."""
    return await _run(tools.status, run_id)


@server.tool()
async def history(run_id: str = "latest") -> str:
    """Every attempt so far: score, parts, settings, prompt and your reasoning."""
    return await _run(tools.history, run_id)


@server.tool()
async def finish(run_id: str, summary: str) -> str:
    """End the run and export the best attempt: recipe (prompt, model, settings) and a ComfyUI workflow.
    `summary`: in plain words, what made the difference."""
    return await _run(tools.finish, run_id, summary)


@server.tool()
async def build_report(run_id: str = "latest") -> str:
    """Write the run's HTML report again (it is also rebuilt after every attempt). Returns its path."""
    return await _run(tools.build_report, run_id)


@server.tool()
async def stop_vision() -> str:
    """Stop the vision model to free GPU memory (it starts again on its own when needed)."""
    return await _run(tools.stop_vision)


def main():
    server.run()


if __name__ == "__main__":
    main()
