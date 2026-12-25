"""Command line: `deskhand serve` and `deskhand eval`."""

import argparse
import logging
import os
import sys
from pathlib import Path

import uvicorn

from .api import create_app
from .evals import run_evals
from .llm import ClaudeModel, KeywordModel, Model
from .samples import add_samples
from .store import Store

DEFAULT_MODEL = "claude-sonnet-5-6"


def choose_model(name: str) -> Model:
    """`auto` uses Claude when there is an API key and the keyword baseline when there is not."""
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if name == "baseline" or (name == "auto" and not has_key):
        return KeywordModel()
    if not has_key:
        sys.exit("Set ANTHROPIC_API_KEY to use Claude, or choose --model baseline.")
    return ClaudeModel(os.environ.get("DESKHAND_MODEL", DEFAULT_MODEL) if name == "auto" else name)


def main() -> None:
    parser = argparse.ArgumentParser(prog="deskhand")
    parser.add_argument("--knowledge", type=Path, default=Path("knowledge"), help="folder with the articles")
    parser.add_argument("--model", default="auto", help="auto, baseline or the name of a Claude model")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="run the app")
    serve.add_argument("--db", type=Path, default=Path("deskhand.db"))
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--samples", action="store_true", help="add a few invented requests to an empty database")

    evals = commands.add_parser("eval", help="measure the agent on the test cases")
    evals.add_argument("--cases", type=Path, default=Path("evals/cases.toml"))

    args = parser.parse_args()
    if not args.knowledge.is_dir():
        sys.exit(f"There is no folder {args.knowledge}. Run this from the project folder or pass --knowledge.")
    model = choose_model(args.model)

    if args.command == "eval":
        sys.exit(0 if run_evals(args.cases, args.knowledge, model) else 1)

    token = os.environ.get("DESKHAND_TOKEN") or None
    if token is None and args.host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("Set DESKHAND_TOKEN before opening Deskhand to the network.")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    store = Store(args.db)
    print(f"Loaded {store.load_articles(args.knowledge)} articles. Drafting with {model.name}.")
    if args.samples:
        add_samples(store)
    uvicorn.run(create_app(store, model, token, Path("web/dist")), host=args.host, port=args.port, log_level="warning")
